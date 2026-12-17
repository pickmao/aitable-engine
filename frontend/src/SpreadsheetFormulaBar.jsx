export default function SpreadsheetFormulaBar({
  activeCellAddress,
  busy,
  clearLabel,
  inputListId,
  isReadOnly,
  onChange,
  onClear,
  onKeyDown,
  onSubmit,
  placeholder,
  selectedCount,
  submitLabel,
  value,
}) {
  return (
    <div className="formula-bar">
      <div className="name-box">{activeCellAddress}</div>
      <div className="formula-input-shell">
        <span className="formula-fx">fx</span>
        <input
          className="formula-input"
          disabled={isReadOnly || !selectedCount}
          list={inputListId}
          value={value}
          onChange={onChange}
          onKeyDown={onKeyDown}
          placeholder={placeholder}
        />
      </div>
      <button
        className="formula-apply-button"
        disabled={busy || isReadOnly || !selectedCount}
        onClick={onSubmit}
      >
        {submitLabel}
      </button>
      <button
        className="ghost-button formula-clear-button"
        disabled={busy || !selectedCount}
        onClick={onClear}
      >
        {clearLabel}
      </button>
    </div>
  );
}
