import assert from 'node:assert/strict';
import test from 'node:test';
import { serializeAnalysis } from '../src/export.js';

const scene = {
  id: null, filename: '= "тест", фото.jpg', kind: 'photo', time_seconds: null,
  width: 20, height: 10,
  detections: [{ class_name: 'apple', confidence: 0.9, bbox: [1, 2, 8, 9] }],
};
const nutrition = { servings: [{ class_name: 'apple', count: 1, grams: 100 }], totals: { kcal: 52 } };

test('CSV escapes a filename and still exports a scene when no fruit was found', () => {
  const [, row] = serializeAnalysis(scene, nutrition, 'csv').split('\r\n');
  assert.ok(row.includes(`"'= ""тест"", фото.jpg"`));
  assert.ok(row.endsWith('"apple",1,0.9,1,2,8,9'));
  const [, emptyRow] = serializeAnalysis({ ...scene, detections: [] }, { servings: [] }, 'csv').split('\r\n');
  assert.ok(emptyRow.endsWith(',"",0,"","","","",""'));
});

test('JSON keeps the frame timestamp, detections and selected portion', () => {
  const result = JSON.parse(serializeAnalysis({ ...scene, kind: 'video', time_seconds: 1.4 }, nutrition, 'json'));
  assert.equal(result.time_seconds, 1.4);
  assert.deepEqual(result.detections, scene.detections);
  assert.deepEqual(result.counts, { apple: 1 });
  assert.deepEqual(result.servings, nutrition.servings);
});
