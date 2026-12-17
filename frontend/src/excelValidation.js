import {
  getCellDataValidation,
  getDataValidationOptions,
} from "./excelTableModel.js";
import { getColumnLabel } from "./tableInteraction.js";

export function normalizeExcelValidationFormulaValue(value) {
  if (value === undefined || value === null) {
    return "";
  }
  let text = String(value).trim();
  if (!text) {
    return "";
  }
  if (text.startsWith("=")) {
    text = text.slice(1).trim();
  }
  if (text.length >= 2 && text[0] === text[text.length - 1] && text[0] === '"') {
    text = text.slice(1, -1).trim();
  }
  return text;
}

export function parseExcelValidationNumber(value) {
  const text = normalizeExcelValidationFormulaValue(value);
  if (!text) {
    return null;
  }
  const parsed = Number(text);
  return Number.isFinite(parsed) ? parsed : null;
}

export function buildExcelValidationUtcDate(year, month, day) {
  const dateValue = Date.UTC(year, month - 1, day);
  if (!Number.isFinite(dateValue)) {
    return null;
  }
  const date = new Date(dateValue);
  if (date.getUTCFullYear() !== year || date.getUTCMonth() !== month - 1 || date.getUTCDate() !== day) {
    return null;
  }
  return dateValue;
}

export function parseExcelValidationDate(value) {
  const text = normalizeExcelValidationFormulaValue(value);
  if (!text) {
    return null;
  }
  const dateFunctionMatch = text.match(/^DATE\(\s*(\d{1,4})\s*,\s*(\d{1,2})\s*,\s*(\d{1,2})\s*\)$/i);
  if (dateFunctionMatch) {
    const year = Number(dateFunctionMatch[1]);
    const month = Number(dateFunctionMatch[2]);
    const day = Number(dateFunctionMatch[3]);
    return buildExcelValidationUtcDate(year, month, day);
  }

  const serial = Number(text);
  if (Number.isFinite(serial)) {
    return Date.UTC(1899, 11, 30) + Math.floor(serial) * 24 * 60 * 60 * 1000;
  }

  const isoDateMatch = text.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/);
  if (isoDateMatch) {
    const year = Number(isoDateMatch[1]);
    const month = Number(isoDateMatch[2]);
    const day = Number(isoDateMatch[3]);
    return buildExcelValidationUtcDate(year, month, day);
  }

  const parsed = Date.parse(text);
  if (!Number.isFinite(parsed)) {
    return null;
  }
  const parsedDate = new Date(parsed);
  return Date.UTC(parsedDate.getUTCFullYear(), parsedDate.getUTCMonth(), parsedDate.getUTCDate());
}

export function parseExcelValidationTime(value) {
  const text = normalizeExcelValidationFormulaValue(value);
  if (!text) {
    return null;
  }
  const timeFunctionMatch = text.match(/^TIME\(\s*(\d{1,2})\s*,\s*(\d{1,2})\s*,\s*(\d{1,2})\s*\)$/i);
  if (timeFunctionMatch) {
    const hours = Number(timeFunctionMatch[1]);
    const minutes = Number(timeFunctionMatch[2]);
    const seconds = Number(timeFunctionMatch[3]);
    if (hours < 0 || hours > 23 || minutes < 0 || minutes > 59 || seconds < 0 || seconds > 59) {
      return null;
    }
    return hours * 3600 + minutes * 60 + seconds;
  }

  const serial = Number(text);
  if (Number.isFinite(serial)) {
    const fraction = ((serial % 1) + 1) % 1;
    return Math.round(fraction * 24 * 60 * 60);
  }

  const timeMatch = text.match(/^(\d{1,2}):(\d{2})(?::(\d{2}))?$/);
  if (!timeMatch) {
    return null;
  }
  const hours = Number(timeMatch[1]);
  const minutes = Number(timeMatch[2]);
  const seconds = Number(timeMatch[3] || 0);
  if (hours < 0 || hours > 23 || minutes < 0 || minutes > 59 || seconds < 0 || seconds > 59) {
    return null;
  }
  return hours * 3600 + minutes * 60 + seconds;
}

export function compareExcelValidationValue(value, operator, first, second) {
  switch (operator || "between") {
    case "between":
      return first !== null && second !== null && value >= first && value <= second;
    case "notBetween":
      return first !== null && second !== null && (value < first || value > second);
    case "equal":
      return first !== null && value === first;
    case "notEqual":
      return first !== null && value !== first;
    case "greaterThan":
      return first !== null && value > first;
    case "greaterThanOrEqual":
      return first !== null && value >= first;
    case "lessThan":
      return first !== null && value < first;
    case "lessThanOrEqual":
      return first !== null && value <= first;
    default:
      return true;
  }
}

export function parseExcelCustomValidationLiteral(value) {
  if (value === undefined || value === null) {
    return "";
  }
  let text = String(value).trim();
  if (text.startsWith("=")) {
    text = text.slice(1).trim();
  }
  if (text.length >= 2 && text[0] === '"' && text[text.length - 1] === '"') {
    return text.slice(1, -1).replace(/""/g, '"');
  }
  if (!text) {
    return "";
  }
  if (/^(TRUE|FALSE)(?:\(\))?$/i.test(text)) {
    return /^TRUE/i.test(text);
  }
  const number = Number(text);
  return Number.isFinite(number) ? number : text;
}

export function excelUtcDateToSerial(dateValue) {
  return (dateValue - Date.UTC(1899, 11, 30)) / (24 * 60 * 60 * 1000);
}

export function parseExcelValueDateTimeNumber(text) {
  const dateTimeMatch = text.match(
    /^(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?)?$/,
  );
  if (dateTimeMatch) {
    const year = Number(dateTimeMatch[1]);
    const month = Number(dateTimeMatch[2]);
    const day = Number(dateTimeMatch[3]);
    const hours = Number(dateTimeMatch[4] || 0);
    const minutes = Number(dateTimeMatch[5] || 0);
    const seconds = Number(dateTimeMatch[6] || 0);
    const dateValue = buildExcelValidationUtcDate(year, month, day);
    if (
      dateValue === null ||
      hours < 0 ||
      hours > 23 ||
      minutes < 0 ||
      minutes > 59 ||
      seconds < 0 ||
      seconds > 59
    ) {
      return null;
    }
    return excelUtcDateToSerial(dateValue) + (hours * 3600 + minutes * 60 + seconds) / 86400;
  }

  const timeMatch = text.match(/^(\d{1,2}):(\d{2})(?::(\d{2}))?$/);
  if (timeMatch) {
    const hours = Number(timeMatch[1]);
    const minutes = Number(timeMatch[2]);
    const seconds = Number(timeMatch[3] || 0);
    if (hours < 0 || hours > 23 || minutes < 0 || minutes > 59 || seconds < 0 || seconds > 59) {
      return null;
    }
    return (hours * 3600 + minutes * 60 + seconds) / 86400;
  }

  return null;
}

export function parseExcelDateValueNumber(value) {
  const text = String(value ?? "").trim();
  if (!text) {
    return null;
  }
  const dateMatch = text.match(/^(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?:[ T]\d{1,2}:\d{2}(?::\d{2})?)?$/);
  if (!dateMatch) {
    return null;
  }
  const dateValue = buildExcelValidationUtcDate(Number(dateMatch[1]), Number(dateMatch[2]), Number(dateMatch[3]));
  return dateValue === null ? null : excelUtcDateToSerial(dateValue);
}

export function parseExcelTimeValueNumber(value) {
  const text = String(value ?? "").trim();
  if (!text) {
    return null;
  }
  const timeMatch = text.match(/^(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}[ T])?(\d{1,2}):(\d{2})(?::(\d{2}))?$/);
  if (!timeMatch) {
    return null;
  }
  const hours = Number(timeMatch[1]);
  const minutes = Number(timeMatch[2]);
  const seconds = Number(timeMatch[3] || 0);
  if (hours < 0 || hours > 23 || minutes < 0 || minutes > 59 || seconds < 0 || seconds > 59) {
    return null;
  }
  return (hours * 3600 + minutes * 60 + seconds) / 86400;
}

export function parseExcelDateTimeFunctionComparisonNumber(value, functionName) {
  const text = normalizeExcelValidationFormulaValue(value);
  if (!text) {
    return null;
  }
  if (/^DATEVALUE$/i.test(functionName)) {
    const dateValue = parseExcelValidationDate(text);
    return dateValue === null ? null : excelUtcDateToSerial(dateValue);
  }
  const timeValue = parseExcelValidationTime(text);
  return timeValue === null ? null : timeValue / 86400;
}

export function parseExcelValueNumber(value) {
  let text = String(value ?? "").trim();
  if (!text) {
    return null;
  }
  let isNegative = false;
  if (text.startsWith("(") && text.endsWith(")")) {
    isNegative = true;
    text = text.slice(1, -1).trim();
  }
  let isPercent = false;
  if (text.endsWith("%")) {
    isPercent = true;
    text = text.slice(0, -1).trim();
  }
  if (text.endsWith("-")) {
    isNegative = true;
    text = text.slice(0, -1).trim();
  }
  text = text.replace(/^[\s$€£¥￥]+/, "").replace(/[\s$€£¥￥]+$/, "").replace(/,/g, "");
  if (!text) {
    return null;
  }
  const fractionMatch = text.match(/^([+-])?(?:(\d+)\s+)?(\d+)\s*\/\s*(\d+)$/);
  if (fractionMatch) {
    const [, signText, wholeText, numeratorText, denominatorText] = fractionMatch;
    const denominator = Number(denominatorText);
    if (!Number.isFinite(denominator) || denominator === 0) {
      return null;
    }
    const whole = wholeText ? Number(wholeText) : 0;
    const numerator = Number(numeratorText);
    let parsedFraction = whole + numerator / denominator;
    if (signText === "-" || isNegative) {
      parsedFraction = -Math.abs(parsedFraction);
    }
    return isPercent ? parsedFraction / 100 : parsedFraction;
  }
  if (!isNegative && !isPercent) {
    const dateTimeNumber = parseExcelValueDateTimeNumber(text);
    if (dateTimeNumber !== null) {
      return dateTimeNumber;
    }
  }
  if (!/^[+-]?(?:\d+|\d*\.\d+)(?:[eE][+-]?\d+)?$/.test(text)) {
    return null;
  }
  const parsed = Number(text);
  if (!Number.isFinite(parsed)) {
    return null;
  }
  const signed = isNegative ? -parsed : parsed;
  return isPercent ? signed / 100 : signed;
}

export function compareExcelCustomValidationValue(left, operator, right) {
  const leftNumber = Number(left);
  const rightNumber = Number(right);
  const canCompareAsNumber =
    left !== "" && right !== "" && Number.isFinite(leftNumber) && Number.isFinite(rightNumber);
  const leftValue = canCompareAsNumber ? leftNumber : String(left);
  const rightValue = canCompareAsNumber ? rightNumber : String(right);
  switch (operator) {
    case "=":
      return leftValue === rightValue;
    case "<>":
      return leftValue !== rightValue;
    case ">":
      return canCompareAsNumber && leftNumber > rightNumber;
    case ">=":
      return canCompareAsNumber && leftNumber >= rightNumber;
    case "<":
      return canCompareAsNumber && leftNumber < rightNumber;
    case "<=":
      return canCompareAsNumber && leftNumber <= rightNumber;
    default:
      return true;
  }
}

export function splitExcelFormulaArgs(argsText) {
  const args = [];
  let current = "";
  let depth = 0;
  let inString = false;
  for (let index = 0; index < argsText.length; index += 1) {
    const char = argsText[index];
    const next = argsText[index + 1];
    if (char === '"') {
      current += char;
      if (inString && next === '"') {
        current += next;
        index += 1;
        continue;
      }
      inString = !inString;
      continue;
    }
    if (!inString && char === "(") {
      depth += 1;
    } else if (!inString && char === ")") {
      depth -= 1;
      if (depth < 0) {
        return null;
      }
    } else if (!inString && char === "," && depth === 0) {
      args.push(current.trim());
      current = "";
      continue;
    }
    current += char;
  }
  if (inString || depth !== 0) {
    return null;
  }
  if (current.trim()) {
    args.push(current.trim());
  }
  return args;
}

export function evaluateExcelCustomValidationExpression(formulaText, value, depth = 0) {
  if (!formulaText || depth > 4) {
    return null;
  }
  const constantMatch = formulaText.match(/^(TRUE|FALSE)\s*\(\s*\)$/i);
  if (constantMatch) {
    return /^TRUE$/i.test(constantMatch[1]);
  }
  const logicalMatch = formulaText.match(/^(AND|OR|XOR)\s*\(([\s\S]*)\)$/i);
  if (logicalMatch) {
    const args = splitExcelFormulaArgs(logicalMatch[2]);
    if (!args?.length) {
      return null;
    }
    const results = args.map((arg) => evaluateExcelCustomValidationExpression(arg, value, depth + 1));
    if (results.some((result) => result === null)) {
      return null;
    }
    if (/^AND$/i.test(logicalMatch[1])) {
      return results.every(Boolean);
    }
    if (/^OR$/i.test(logicalMatch[1])) {
      return results.some(Boolean);
    }
    return results.filter(Boolean).length % 2 === 1;
  }
  const notMatch = formulaText.match(/^NOT\s*\(([\s\S]*)\)$/i);
  if (notMatch) {
    const result = evaluateExcelCustomValidationExpression(notMatch[1].trim(), value, depth + 1);
    return result === null ? null : !result;
  }

  const cellRefPattern = "\\$?[A-Z]{1,3}\\$?\\d+";
  const quotedTextPattern = '"(?:""|[^"])*"';
  const lenMatch = formulaText.match(
    new RegExp(`^LEN\\(\\s*${cellRefPattern}\\s*\\)\\s*(=|<>|>=|<=|>|<)\\s*(.+)$`, "i"),
  );
  if (lenMatch) {
    const right = parseExcelCustomValidationLiteral(lenMatch[2]);
    return compareExcelCustomValidationValue(String(value ?? "").length, lenMatch[1], right);
  }
  const nestedLenMatch = formulaText.match(
    new RegExp(`^LEN\\(\\s*(TRIM|UPPER|LOWER)\\(\\s*${cellRefPattern}\\s*\\)\\s*\\)\\s*(=|<>|>=|<=|>|<)\\s*(.+)$`, "i"),
  );
  if (nestedLenMatch) {
    const sourceText = String(value ?? "");
    let actual = sourceText;
    if (/^TRIM$/i.test(nestedLenMatch[1])) {
      actual = sourceText.trim().replace(/\s+/g, " ");
    } else if (/^UPPER$/i.test(nestedLenMatch[1])) {
      actual = sourceText.toUpperCase();
    } else if (/^LOWER$/i.test(nestedLenMatch[1])) {
      actual = sourceText.toLowerCase();
    }
    const right = parseExcelCustomValidationLiteral(nestedLenMatch[3]);
    return compareExcelCustomValidationValue(actual.length, nestedLenMatch[2], right);
  }
  const substituteLenMatch = formulaText.match(
    new RegExp(
      `^LEN\\(\\s*SUBSTITUTE\\(\\s*${cellRefPattern}\\s*,\\s*(${quotedTextPattern})\\s*,\\s*(${quotedTextPattern})\\s*\\)\\s*\\)\\s*(=|<>|>=|<=|>|<)\\s*(.+)$`,
      "i",
    ),
  );
  if (substituteLenMatch) {
    const oldText = String(parseExcelCustomValidationLiteral(substituteLenMatch[1]));
    if (!oldText) {
      return null;
    }
    const newText = String(parseExcelCustomValidationLiteral(substituteLenMatch[2]));
    const actual = String(value ?? "").split(oldText).join(newText);
    const right = parseExcelCustomValidationLiteral(substituteLenMatch[4]);
    return compareExcelCustomValidationValue(actual.length, substituteLenMatch[3], right);
  }
  const leftRightMatch = formulaText.match(
    new RegExp(`^(LEFT|RIGHT)\\(\\s*${cellRefPattern}\\s*,\\s*(\\d+)\\s*\\)\\s*(=|<>|>=|<=|>|<)\\s*(.+)$`, "i"),
  );
  if (leftRightMatch) {
    const count = Number(leftRightMatch[2]);
    if (!Number.isInteger(count) || count < 0) {
      return null;
    }
    const sourceText = String(value ?? "");
    const actual = /^LEFT$/i.test(leftRightMatch[1]) ? sourceText.slice(0, count) : sourceText.slice(-count);
    const right = parseExcelCustomValidationLiteral(leftRightMatch[4]);
    return compareExcelCustomValidationValue(actual, leftRightMatch[3], right);
  }
  const midMatch = formulaText.match(
    new RegExp(
      `^MID\\(\\s*${cellRefPattern}\\s*,\\s*(\\d+)\\s*,\\s*(\\d+)\\s*\\)\\s*(=|<>|>=|<=|>|<)\\s*(.+)$`,
      "i",
    ),
  );
  if (midMatch) {
    const start = Number(midMatch[1]);
    const count = Number(midMatch[2]);
    if (!Number.isInteger(start) || !Number.isInteger(count) || start < 1 || count < 0) {
      return null;
    }
    const actual = String(value ?? "").slice(start - 1, start - 1 + count);
    const right = parseExcelCustomValidationLiteral(midMatch[4]);
    return compareExcelCustomValidationValue(actual, midMatch[3], right);
  }
  const textTransformMatch = formulaText.match(
    new RegExp(`^(TRIM|UPPER|LOWER)\\(\\s*${cellRefPattern}\\s*\\)\\s*(=|<>|>=|<=|>|<)\\s*(.+)$`, "i"),
  );
  if (textTransformMatch) {
    const sourceText = String(value ?? "");
    let actual = sourceText;
    if (/^TRIM$/i.test(textTransformMatch[1])) {
      actual = sourceText.trim().replace(/\s+/g, " ");
    } else if (/^UPPER$/i.test(textTransformMatch[1])) {
      actual = sourceText.toUpperCase();
    } else if (/^LOWER$/i.test(textTransformMatch[1])) {
      actual = sourceText.toLowerCase();
    }
    const right = parseExcelCustomValidationLiteral(textTransformMatch[3]);
    return compareExcelCustomValidationValue(actual, textTransformMatch[2], right);
  }
  const substituteMatch = formulaText.match(
    new RegExp(
      `^SUBSTITUTE\\(\\s*${cellRefPattern}\\s*,\\s*(${quotedTextPattern})\\s*,\\s*(${quotedTextPattern})\\s*\\)\\s*(=|<>|>=|<=|>|<)\\s*(.+)$`,
      "i",
    ),
  );
  if (substituteMatch) {
    const oldText = String(parseExcelCustomValidationLiteral(substituteMatch[1]));
    if (!oldText) {
      return null;
    }
    const newText = String(parseExcelCustomValidationLiteral(substituteMatch[2]));
    const actual = String(value ?? "").split(oldText).join(newText);
    const right = parseExcelCustomValidationLiteral(substituteMatch[4]);
    return compareExcelCustomValidationValue(actual, substituteMatch[3], right);
  }
  const countBlankMatch = formulaText.match(
    new RegExp(`^COUNTBLANK\\(\\s*${cellRefPattern}\\s*\\)\\s*(=|<>|>=|<=|>|<)\\s*(.+)$`, "i"),
  );
  if (countBlankMatch) {
    const right = parseExcelCustomValidationLiteral(countBlankMatch[2]);
    const blankCount = String(value ?? "").trim() === "" ? 1 : 0;
    return compareExcelCustomValidationValue(blankCount, countBlankMatch[1], right);
  }
  const countAMatch = formulaText.match(
    new RegExp(`^COUNTA\\(\\s*${cellRefPattern}\\s*\\)\\s*(=|<>|>=|<=|>|<)\\s*(.+)$`, "i"),
  );
  if (countAMatch) {
    const right = parseExcelCustomValidationLiteral(countAMatch[2]);
    const nonBlankCount = String(value ?? "").trim() === "" ? 0 : 1;
    return compareExcelCustomValidationValue(nonBlankCount, countAMatch[1], right);
  }
  const valueMatch = formulaText.match(
    new RegExp(`^VALUE\\(\\s*${cellRefPattern}\\s*\\)\\s*(=|<>|>=|<=|>|<)\\s*(.+)$`, "i"),
  );
  if (valueMatch) {
    const actual = parseExcelValueNumber(value);
    const right = parseExcelValueNumber(parseExcelCustomValidationLiteral(valueMatch[2]));
    if (actual === null || right === null) {
      return false;
    }
    return compareExcelCustomValidationValue(actual, valueMatch[1], right);
  }
  const dateTimeValueMatch = formulaText.match(
    new RegExp(`^(DATEVALUE|TIMEVALUE)\\(\\s*${cellRefPattern}\\s*\\)\\s*(=|<>|>=|<=|>|<)\\s*(.+)$`, "i"),
  );
  if (dateTimeValueMatch) {
    const functionName = dateTimeValueMatch[1];
    const actual = /^DATEVALUE$/i.test(functionName)
      ? parseExcelDateValueNumber(value)
      : parseExcelTimeValueNumber(value);
    const right = parseExcelDateTimeFunctionComparisonNumber(dateTimeValueMatch[3], functionName);
    if (actual === null || right === null) {
      return false;
    }
    return compareExcelCustomValidationValue(actual, dateTimeValueMatch[2], right);
  }
  const dateTimeTypeMatch = formulaText.match(
    new RegExp(`^(ISNUMBER|ISERROR)\\(\\s*(DATEVALUE|TIMEVALUE)\\(\\s*${cellRefPattern}\\s*\\)\\s*\\)$`, "i"),
  );
  if (dateTimeTypeMatch) {
    const parsed = /^DATEVALUE$/i.test(dateTimeTypeMatch[2])
      ? parseExcelDateValueNumber(value)
      : parseExcelTimeValueNumber(value);
    const isNumber = parsed !== null;
    return /^ISNUMBER$/i.test(dateTimeTypeMatch[1]) ? isNumber : !isNumber;
  }
  const valueTypeMatch = formulaText.match(
    new RegExp(`^(ISNUMBER|ISERROR)\\(\\s*VALUE\\(\\s*${cellRefPattern}\\s*\\)\\s*\\)$`, "i"),
  );
  if (valueTypeMatch) {
    const isNumber = parseExcelValueNumber(value) !== null;
    return /^ISNUMBER$/i.test(valueTypeMatch[1]) ? isNumber : !isNumber;
  }
  const directMatch = formulaText.match(new RegExp(`^${cellRefPattern}\\s*(=|<>|>=|<=|>|<)\\s*(.+)$`, "i"));
  if (directMatch) {
    const right = parseExcelCustomValidationLiteral(directMatch[2]);
    return compareExcelCustomValidationValue(String(value ?? ""), directMatch[1], right);
  }
  const exactMatch = formulaText.match(
    new RegExp(`^EXACT\\(\\s*(?:${cellRefPattern}\\s*,\\s*(${quotedTextPattern})|(${quotedTextPattern})\\s*,\\s*${cellRefPattern})\\s*\\)$`, "i"),
  );
  if (exactMatch) {
    const expected = String(parseExcelCustomValidationLiteral(exactMatch[1] || exactMatch[2]));
    return String(value ?? "") === expected;
  }
  const textSearchMatch = formulaText.match(
    new RegExp(
      `^(ISNUMBER|ISERROR)\\(\\s*(SEARCH|FIND)\\(\\s*(${quotedTextPattern})\\s*,\\s*${cellRefPattern}\\s*\\)\\s*\\)$`,
      "i",
    ),
  );
  if (textSearchMatch) {
    const needle = String(parseExcelCustomValidationLiteral(textSearchMatch[3]));
    const cellText = String(value ?? "");
    const found =
      /^SEARCH$/i.test(textSearchMatch[2])
        ? cellText.toLowerCase().includes(needle.toLowerCase())
        : cellText.includes(needle);
    return /^ISNUMBER$/i.test(textSearchMatch[1]) ? found : !found;
  }
  const isNumberMatch = formulaText.match(new RegExp(`^ISNUMBER\\(\\s*${cellRefPattern}\\s*\\)$`, "i"));
  if (isNumberMatch) {
    const number = Number(value);
    return String(value ?? "").trim() !== "" && Number.isFinite(number);
  }
  const isTextMatch = formulaText.match(new RegExp(`^ISTEXT\\(\\s*${cellRefPattern}\\s*\\)$`, "i"));
  if (isTextMatch) {
    return String(value ?? "").trim() !== "" && !Number.isFinite(Number(value));
  }
  const isBlankMatch = formulaText.match(new RegExp(`^ISBLANK\\(\\s*${cellRefPattern}\\s*\\)$`, "i"));
  if (isBlankMatch) {
    return String(value ?? "").trim() === "";
  }
  const isLogicalMatch = formulaText.match(new RegExp(`^ISLOGICAL\\(\\s*${cellRefPattern}\\s*\\)$`, "i"));
  if (isLogicalMatch) {
    return /^(TRUE|FALSE)$/i.test(String(value ?? "").trim());
  }
  const isNonTextMatch = formulaText.match(new RegExp(`^ISNONTEXT\\(\\s*${cellRefPattern}\\s*\\)$`, "i"));
  if (isNonTextMatch) {
    const normalized = String(value ?? "").trim();
    return normalized === "" || Number.isFinite(Number(normalized)) || /^(TRUE|FALSE)$/i.test(normalized);
  }
  const evenOddMatch = formulaText.match(new RegExp(`^(ISEVEN|ISODD)\\(\\s*${cellRefPattern}\\s*\\)$`, "i"));
  if (evenOddMatch) {
    const normalized = String(value ?? "").trim();
    const number = Number(normalized);
    if (normalized === "" || !Number.isFinite(number)) {
      return false;
    }
    const isEven = Math.abs(Math.trunc(number)) % 2 === 0;
    return /^ISEVEN$/i.test(evenOddMatch[1]) ? isEven : !isEven;
  }
  return null;
}

export function evaluateBasicExcelCustomValidationFormula(formula, value) {
  const formulaText = normalizeExcelValidationFormulaValue(formula);
  if (!formulaText) {
    return null;
  }
  return evaluateExcelCustomValidationExpression(formulaText, value);
}

export function describeExcelValidationRule(validation) {
  const type = validation?.type || "custom";
  const operator = validation?.operator || "between";
  const first = validation?.formula1;
  const second = validation?.formula2;
  if (operator === "between" || operator === "notBetween") {
    return `${type} ${operator} ${first} and ${second}`;
  }
  return `${type} ${operator} ${first}`;
}

export function formatExcelValidationFailureMessage(validation, fallbackMessage) {
  const parts = [];
  if (validation?.errorTitle) {
    parts.push(String(validation.errorTitle));
  }
  if (validation?.error) {
    parts.push(String(validation.error));
  }
  if (!parts.length && fallbackMessage) {
    parts.push(fallbackMessage);
  }
  if (validation?.promptTitle || validation?.prompt) {
    const promptParts = [validation.promptTitle, validation.prompt].filter(Boolean).map((part) => String(part));
    if (promptParts.length) {
      parts.push(`Hint: ${promptParts.join(" - ")}`);
    }
  }
  return parts.filter(Boolean).join(" ");
}

export function validateExcelDataValidationValue(validation, value) {
  if (!validation) {
    return { valid: true };
  }

  const textValue = String(value ?? "");
  if (!textValue.trim()) {
    return validation.allowBlank === false
      ? { valid: false, message: "Excel validation does not allow blank values." }
      : { valid: true };
  }

  const options = getDataValidationOptions(validation);
  if (validation.type === "list" && options.length) {
    return options.includes(textValue)
      ? { valid: true }
      : {
          valid: false,
          message: `Value must match Excel validation options: ${options.slice(0, 8).join(", ")}`,
        };
  }

  if (validation.type === "whole" || validation.type === "decimal") {
    const numericValue = Number(textValue);
    if (!Number.isFinite(numericValue)) {
      return { valid: false, message: "Excel validation expects a number." };
    }
    if (validation.type === "whole" && !Number.isInteger(numericValue)) {
      return { valid: false, message: "Excel validation expects a whole number." };
    }

    const first = parseExcelValidationNumber(validation.formula1);
    const second = parseExcelValidationNumber(validation.formula2);
    if (first === null && second === null) {
      return { valid: true };
    }
    return compareExcelValidationValue(numericValue, validation.operator, first, second)
      ? { valid: true }
      : { valid: false, message: `Value must satisfy Excel validation: ${describeExcelValidationRule(validation)}.` };
  }

  if (validation.type === "textLength") {
    const first = parseExcelValidationNumber(validation.formula1);
    const second = parseExcelValidationNumber(validation.formula2);
    if (first === null && second === null) {
      return { valid: true };
    }
    return compareExcelValidationValue(textValue.length, validation.operator, first, second)
      ? { valid: true }
      : {
          valid: false,
          message: `Text length must satisfy Excel validation: ${describeExcelValidationRule(validation)}.`,
        };
  }

  if (validation.type === "date") {
    const dateValue = parseExcelValidationDate(textValue);
    if (dateValue === null) {
      return { valid: false, message: "Excel validation expects a date." };
    }
    const first = parseExcelValidationDate(validation.formula1);
    const second = parseExcelValidationDate(validation.formula2);
    if (first === null && second === null) {
      return { valid: true };
    }
    return compareExcelValidationValue(dateValue, validation.operator, first, second)
      ? { valid: true }
      : { valid: false, message: `Date must satisfy Excel validation: ${describeExcelValidationRule(validation)}.` };
  }

  if (validation.type === "time") {
    const timeValue = parseExcelValidationTime(textValue);
    if (timeValue === null) {
      return { valid: false, message: "Excel validation expects a time." };
    }
    const first = parseExcelValidationTime(validation.formula1);
    const second = parseExcelValidationTime(validation.formula2);
    if (first === null && second === null) {
      return { valid: true };
    }
    return compareExcelValidationValue(timeValue, validation.operator, first, second)
      ? { valid: true }
      : { valid: false, message: `Time must satisfy Excel validation: ${describeExcelValidationRule(validation)}.` };
  }

  if (validation.type === "custom") {
    const customResult = evaluateBasicExcelCustomValidationFormula(validation.formula1, textValue);
    if (customResult === false) {
      return {
        valid: false,
        message: `Value must satisfy Excel validation formula: ${validation.formula1}.`,
      };
    }
  }

  return { valid: true };
}

export function getExcelValidationFailure(cells, table, value) {
  for (const cell of cells) {
    const validation = getCellDataValidation(table, cell.row, cell.column, cell.rowIndex, cell.columnIndex);
    const result = validateExcelDataValidationValue(validation, value);
    if (!result.valid) {
      const address = `${getColumnLabel(cell.columnIndex)}${cell.rowIndex + 1}`;
      return `${address}: ${formatExcelValidationFailureMessage(validation, result.message)}`;
    }
  }
  return "";
}
