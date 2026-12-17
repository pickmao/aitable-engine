function normalizedNumber(source) {
  const [base, power = '0'] = source.toLowerCase().split('e');
  const negative = base.startsWith('-');
  const unsigned = base.replace(/^[+-]/, '');
  const [integer, fractional = ''] = unsigned.split('.');
  let digits = (integer + fractional).replace(/^0+/, '');
  let exponent = Number(power) - fractional.length;
  if (!digits) return '0';
  while (digits.endsWith('0')) { digits = digits.slice(0, -1); exponent += 1; }
  return `${negative ? '-' : ''}${digits}e${exponent}`;
}

export function parseValue(column, draft) {
  const type = String(column.type || 'text').toLowerCase();
  if (draft === null) return null;
  if (['number', 'numeric', 'integer', 'float', 'decimal'].includes(type)) {
    if (draft.trim() === '') return null;
    if (!/^[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i.test(draft.trim())) throw new Error('Invalid number');
    const value = Number(draft);
    if (!Number.isFinite(value) || (Number.isInteger(value) && !Number.isSafeInteger(value)) || (type === 'integer' && !Number.isInteger(value))) throw new Error('Number is outside the supported range');
    if (normalizedNumber(draft.trim()) !== normalizedNumber(String(value))) throw new Error('Number exceeds the supported precision');
    return value;
  }
  if (['boolean', 'bool'].includes(type)) {
    if (draft === 'true') return true;
    if (draft === 'false') return false;
    if (draft === '') return null;
    throw new Error('Invalid boolean');
  }
  if (['date', 'datetime'].includes(type) && draft !== '') {
    if (!/^\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})?)?$/.test(draft) || !Number.isFinite(Date.parse(draft))) throw new Error('Invalid date');
    const day = draft.slice(0, 10);
    if (new Date(`${day}T00:00:00Z`).toISOString().slice(0, 10) !== day) throw new Error('Invalid date');
  }
  if (type === 'select') {
    const options = column.options || column.enum || column.validation?.options;
    if (Array.isArray(options) && !options.includes(draft)) throw new Error('Choose a valid option');
    return draft;
  }
  if (!['text', 'string', 'date', 'datetime'].includes(type)) throw new Error(`Column type ${type} is not editable in this version`);
  return draft;
}
