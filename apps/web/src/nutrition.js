const fruit = {
  apple: { name: 'Яблоко', color: 'apple' },
  banana: { name: 'Банан', color: 'banana' },
  pear: { name: 'Груша', color: 'pear' },
  orange: { name: 'Апельсин', color: 'orange' },
};

const nutrients = ['kcal', 'protein', 'fat', 'carbs'];
const decimal = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 1 });
const displayTime = new Intl.DateTimeFormat('ru-RU', { hour: '2-digit', minute: '2-digit' });

export const minGrams = 0.01;
export const maxGrams = 50000;

export function validGrams(value) {
  const grams = Number(value);
  return grams >= minGrams && grams <= maxGrams;
}

export function fruitInfo(className) {
  return fruit[className] ?? { name: className, color: 'pear' };
}

export function formatNumber(value) {
  return decimal.format(value ?? 0);
}

export function formatDate(value) {
  const date = value.length === 10 ? value : getLocalDate(new Date(value));
  return date.split('-').reverse().join('/');
}

export function parseDate(value) {
  const parts = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(value.trim());
  if (!parts || parts[3] === '0000') return null;
  const [, day, month, year] = parts;
  const iso = `${year}-${month}-${day}`;
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) || date.toISOString().slice(0, 10) !== iso ? null : iso;
}

export function formatTime(value) {
  return displayTime.format(new Date(value));
}

export function getLocalDate(date = new Date()) {
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  const year = String(date.getFullYear()).padStart(4, '0');
  return `${year}-${month}-${day}`;
}

export function getGramOverrides(values) {
  return Object.fromEntries(
    Object.entries(values)
      .filter(([, value]) => validGrams(value))
      .map(([name, value]) => [name, Number(value)]),
  );
}

export function getNutrition(analysis, values) {
  const overrides = getGramOverrides(values);
  if (!Object.keys(overrides).length) return { servings: analysis.servings, totals: analysis.totals };

  const totals = { grams: 0, kcal: 0, protein: 0, fat: 0, carbs: 0 };
  const servings = analysis.servings.map((serving) => {
    const grams = overrides[serving.class_name];
    const updated = grams === undefined ? serving : { ...serving, grams };
    if (grams !== undefined) {
      for (const key of nutrients) updated[key] = serving.per_100g[key] * grams / 100;
    }
    for (const key of ['grams', ...nutrients]) totals[key] += updated[key];
    return updated;
  });
  for (const key of Object.keys(totals)) totals[key] = Number(totals[key].toFixed(4));
  return { servings, totals };
}
