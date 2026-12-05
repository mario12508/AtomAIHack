import assert from 'node:assert/strict';
import test from 'node:test';
import { formatDate, getLocalDate, getNutrition, parseDate } from '../src/nutrition.js';
import { frameSize, frameTime } from '../src/video.js';

test('changing a portion updates every nutrient and preserves other fruit', () => {
  const analysis = {
    servings: [
      { class_name: 'apple', count: 2, grams: 360, kcal: 187.2, protein: 1.08, fat: 0.72, carbs: 50.4,
        per_100g: { kcal: 52, protein: 0.3, fat: 0.2, carbs: 14 } },
      { class_name: 'banana', count: 1, grams: 120, kcal: 106.8, protein: 1.32, fat: 0.36, carbs: 27.6,
        per_100g: { kcal: 89, protein: 1.1, fat: 0.3, carbs: 23 } },
    ],
    totals: { grams: 480, kcal: 294, protein: 2.4, fat: 1.08, carbs: 78 },
  };

  const { servings, totals } = getNutrition(analysis, { apple: '150', banana: '' });
  assert.deepEqual(totals, { grams: 270, kcal: 184.8, protein: 1.77, fat: 0.66, carbs: 48.6 });
  assert.equal(servings[0].count, 2);
  assert.deepEqual(servings[1], analysis.servings[1]);
});

test('returns the local calendar date used by diary requests', () => {
  assert.equal(getLocalDate(new Date(2026, 11, 5, 0, 15)), '2026-12-05');
});

test('samples an actual video frame near the endpoint and downscales without stretching', () => {
  assert.equal(frameTime(12, 12), 11.96);
  assert.equal(frameTime(0, 0.02), 0);
  assert.equal(frameTime(4, 12), 4);
  assert.deepEqual(frameSize(3840, 2160), [1600, 900]);
  assert.deepEqual(frameSize(640, 960), [640, 960]);
});
test('displays and parses day/month/year while keeping calendar dates stable', () => {
  assert.equal(formatDate('2026-03-05'), '05/03/2026');
  assert.equal(formatDate(new Date(2026, 2, 5, 0, 15).toISOString()), '05/03/2026');
  assert.equal(parseDate('05/03/2026'), '2026-03-05');
  assert.equal(parseDate('29/02/2024'), '2024-02-29');
  assert.equal(parseDate('29/02/2026'), null);
  assert.equal(parseDate('01/01/0000'), null);
});
