import io
import os
import unittest
from email import policy
from email.parser import BytesParser
from uuid import uuid4

import httpx2
from fastapi.testclient import TestClient
from PIL import Image

from main import app
from recognition import compress_image


def make_photo(width=20, height=10, *, orientation=1):
    photo = Image.new("RGB", (width, height), "orange")
    exif = Image.Exif()
    exif[274] = orientation
    output = io.BytesIO()
    photo.save(output, "JPEG", exif=exif)
    return output.getvalue()


class ImageTests(unittest.TestCase):
    def test_compression_rotates_resizes_and_strips_exif(self):
        jpeg, width, height = compress_image(io.BytesIO(make_photo(1600, 800, orientation=6)))
        with Image.open(io.BytesIO(jpeg)) as image:
            self.assertEqual((width, height), (640, 1280))
            self.assertEqual(image.size, (640, 1280))
            self.assertEqual(image.format, "JPEG")
            self.assertFalse(image.getexif())


@unittest.skipUnless(os.environ.get("DATABASE_URL"), "requires an isolated PostgreSQL database")
class ApiTests(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app))
        self.other = TestClient(app)
        self.addCleanup(self.other.close)
        self.emails = []
        self.addCleanup(self.clean_accounts)
        app.state.vision = self.enterContext(httpx2.Client(base_url="http://vision:8001", transport=httpx2.MockTransport(self.detect)))

    def clean_accounts(self):
        with app.state.pool.connection() as connection:
            connection.execute("DELETE FROM users WHERE email = ANY(%s)", (self.emails,))

    def detect(self, request):
        body = b"Content-Type: " + request.headers["content-type"].encode() + b"\r\n\r\n" + request.content
        [part] = BytesParser(policy=policy.default).parsebytes(body).iter_parts()
        self.assertEqual(part.get_param("name", header="Content-Disposition"), "image")
        with Image.open(io.BytesIO(part.get_payload(decode=True))) as image:
            self.assertEqual(image.format, "JPEG")
            width, height = image.size
        return httpx2.Response(200, json={
            "width": width,
            "height": height,
            "model": "test-detector",
            "detections": [
                {"class_id": 0, "class_name": "apple", "confidence": 0.9, "bbox": [0, 0, 5, 5]},
                {"class_id": 0, "class_name": "apple", "confidence": 0.8, "bbox": [5, 0, 10, 5]},
                {"class_id": 4, "class_name": "potato", "confidence": 0.9, "bbox": [0, 5, 5, 10]},
            ],
        })

    def analyze(self, client, **fields):
        return client.post("/api/analyses", data=fields, files={"image": ("fruit.jpg", make_photo(), "image/jpeg")})

    def register(self, client):
        credentials = {"email": f"{uuid4()}@example.com", "password": "correct horse battery staple"}
        self.emails.append(credentials["email"])
        response = client.post("/api/auth/register", json={"name": "Test user", **credentials})
        self.assertEqual(response.status_code, 201, response.text)
        self.assertIn("HttpOnly", response.headers["set-cookie"])
        self.assertIn("SameSite=lax", response.headers["set-cookie"])
        return credentials, response.json()["user"]

    def test_guests_analyze_photos_and_video_frames_without_history(self):
        self.assertEqual(self.client.get("/api/auth/me").json(), {"user": None})
        photo = self.analyze(self.client, kind="photo").json()
        self.assertIsNone(photo["id"])
        self.assertTrue(photo["image_url"].startswith("data:image/jpeg;base64,"))
        self.assertEqual([d["class_name"] for d in photo["detections"]], ["apple", "apple"])
        self.assertEqual(photo["servings"][0]["count"], 2)
        self.assertEqual(photo["totals"], {"grams": 360, "kcal": 187.2, "protein": 0.94, "fat": 0.61, "carbs": 49.72})
        video = self.analyze(self.client, kind="video", time_seconds="2.5", save="true").json()
        self.assertIsNone(video["id"])
        self.assertEqual(video["time_seconds"], 2.5)
        self.assertEqual(self.client.get("/api/history").status_code, 401)

    def test_stored_images_and_diary_belong_to_account_and_keep_independent_history(self):
        credentials, user = self.register(self.client)
        self.register(self.other)
        photo = self.analyze(self.client, kind="photo").json()
        self.assertIsNotNone(photo["id"])
        preview = self.analyze(self.client, kind="video", time_seconds="2.5").json()
        self.assertIsNone(preview["id"])
        video = self.analyze(self.client, kind="video", time_seconds="2.5", save="true").json()
        self.assertIsNotNone(video["id"])
        history = self.client.get("/api/history", params={"limit": 1}).json()
        self.assertEqual(history["total"], 2)
        self.assertEqual([item["id"] for item in history["items"]], [video["id"]])
        self.assertEqual(self.client.get(photo["image_url"]).headers["content-type"], "image/jpeg")
        self.assertEqual(self.other.get(photo["image_url"]).status_code, 404)
        self.assertEqual(self.other.delete(f"/api/history/{photo['id']}").status_code, 404)
        diary_body = {"analysis_id": photo["id"], "date": "2026-12-05", "grams_by_class": {"apple": 130}}
        self.assertEqual(self.other.post("/api/diary", json=diary_body).status_code, 404)
        response = self.client.post("/api/diary", json=diary_body)
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["totals"], {"grams": 130, "kcal": 67.6, "protein": 0.34, "fat": 0.22, "carbs": 17.95})
        self.assertEqual(self.client.delete(f"/api/history/{photo['id']}").status_code, 204)
        diary = self.client.get("/api/diary?date=2026-12-05").json()
        [entry] = diary["items"]
        self.assertIsNone(entry["analysis_id"])
        self.assertEqual(entry["filename"], "fruit.jpg")
        self.assertEqual(diary["totals"], response.json()["totals"])
        self.assertEqual(self.other.delete(f"/api/diary/{entry['id']}").status_code, 404)
        token = self.client.cookies.get("fruit_session")
        self.assertEqual(self.client.post("/api/auth/logout").status_code, 204)
        self.assertEqual(self.client.get("/api/auth/me", headers={"Cookie": f"fruit_session={token}"}).json(), {"user": None})
        self.assertEqual(self.client.post("/api/auth/login", json=credentials).json(), {"user": user})
        self.assertEqual(self.client.delete(f"/api/diary/{entry['id']}").status_code, 204)

    def test_rejects_invalid_and_cross_origin_requests(self):
        invalid = self.client.post("/api/analyses", data={"kind": "photo"}, files={"image": ("invalid.jpg", b"not an image")})
        self.assertEqual(invalid.status_code, 422)
        huge = self.client.post("/api/analyses", data={"kind": "photo"}, files={"image": ("huge.jpg", b"x" * (12 * 1024 * 1024 + 1))})
        self.assertEqual(huge.status_code, 413)
        self.assertEqual(self.analyze(self.client, kind="video", time_seconds="nan").status_code, 422)
        self.assertEqual(self.client.post("/api/auth/logout", headers={"Origin": "https://unrelated.example"}).status_code, 403)

    def test_analysis_rejects_unknown_form_fields(self):
        self.assertEqual(self.analyze(self.client, kind="photo", unexpected="data").status_code, 422)


if __name__ == "__main__":
    unittest.main()
