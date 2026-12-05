function csvCell(value) {
  if (value == null) return '';
  if (typeof value !== 'string') return String(value);
  const safe = /^[\s]*[=+\-@]|^[\t\r\n]/u.test(value) ? "'" + value : value;
  return '"' + safe.replaceAll('"', '""') + '"';
}

export function serializeAnalysis(result, { servings, totals }, format) {
  const { id, filename, kind, created_at, time_seconds, width, height, detections } = result;
  const counts = Object.fromEntries(servings.map(({ class_name, count }) => [class_name, count]));
  const scene = { id, filename, kind, created_at, time_seconds, width, height };
  if (format === 'json') return JSON.stringify({ ...scene, detections, counts, servings, totals }, null, 2);

  const header = [...Object.keys(scene), 'class_name', 'class_count', 'confidence', 'x1', 'y1', 'x2', 'y2'];
  const rows = detections.map(({ class_name, confidence, bbox }) => [
    ...Object.values(scene), class_name, counts[class_name], confidence, ...bbox,
  ]);
  if (!rows.length) rows.push([...Object.values(scene), '', 0, '', '', '', '', '']);
  return '\uFEFF' + [header, ...rows].map((row) => row.map(csvCell).join(',')).join('\r\n') + '\r\n';
}

export function downloadAnalysis(result, nutrition, format) {
  const body = serializeAnalysis(result, nutrition, format);
  const type = format === 'json' ? 'application/json' : 'text/csv;charset=utf-8';
  const url = URL.createObjectURL(new Blob([body], { type }));
  const link = document.createElement('a');
  link.href = url;
  link.download = `fruitlens-${result.id ?? 'result'}.${format}`;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
