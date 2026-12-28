import { useState } from 'react';

interface ImportModalProps {
  onClose: () => void;
  onImportText: (name: string, text: string, ext: string) => Promise<void>;
  onImportPath: (filePath: string, name: string) => Promise<void>;
}

const SAMPLE_SNIPPET = `[
  {"quarter": "Q1", "region": "NA", "revenue": 142000, "deals": 18},
  {"quarter": "Q2", "region": "NA", "revenue": 168500, "deals": 22},
  {"quarter": "Q1", "region": "EU", "revenue": 94000, "deals": 12},
  {"quarter": "Q2", "region": "EU", "revenue": 118000, "deals": 15}
]`;

export function ImportModal({ onClose, onImportText, onImportPath }: ImportModalProps) {
  const [mode, setMode] = useState<'paste' | 'file'>('paste');
  const [name, setName] = useState('');
  const [ext, setExt] = useState('.json');
  const [text, setText] = useState('');
  const [filePath, setFilePath] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      if (mode === 'paste') {
        if (!text.trim()) throw new Error('Paste JSON, JSONL, or CSV data first.');
        await onImportText(name.trim() || 'Pasted Dataset', text, ext);
      } else {
        if (!filePath.trim()) throw new Error('Enter a local file path.');
        await onImportPath(filePath.trim(), name.trim());
      }
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <form
        className="modal"
        onClick={(e) => e.stopPropagation()}
        onSubmit={handleSubmit}
      >
        <div className="modal-header">
          <span>Import Dataset</span>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}>
            ✕
          </button>
        </div>

        <div className="modal-body">
          <div className="segmented" style={{ alignSelf: 'flex-start' }}>
            <button
              type="button"
              className={mode === 'paste' ? 'active' : ''}
              onClick={() => setMode('paste')}
            >
              Paste Data
            </button>
            <button
              type="button"
              className={mode === 'file' ? 'active' : ''}
              onClick={() => setMode('file')}
            >
              Local File Path
            </button>
          </div>

          {error && <div className="error-banner">{error}</div>}

          <div>
            <label className="field-label" htmlFor="ds-name">
              Dataset name
            </label>
            <input
              id="ds-name"
              className="input"
              style={{ width: '100%' }}
              placeholder="e.g., Quarterly Sales"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </div>

          {mode === 'paste' ? (
            <>
              <div>
                <label className="field-label" htmlFor="ds-format">
                  Format
                </label>
                <select
                  id="ds-format"
                  className="select"
                  value={ext}
                  onChange={(e) => setExt(e.target.value)}
                >
                  <option value=".json">JSON / JSONL</option>
                  <option value=".csv">CSV</option>
                </select>
              </div>
              <div>
                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    marginBottom: 4,
                  }}
                >
                  <label className="field-label" htmlFor="ds-text" style={{ margin: 0 }}>
                    Data payload
                  </label>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    onClick={() => {
                      setExt('.json');
                      setName((n) => n || 'Regional Sales');
                      setText(SAMPLE_SNIPPET);
                    }}
                  >
                    Fill example
                  </button>
                </div>
                <textarea
                  id="ds-text"
                  className="textarea"
                  style={{ width: '100%', minHeight: 190, fontFamily: 'var(--font-mono)' }}
                  placeholder='[{"id": 1, "name": "Alice", "score": 95}]'
                  value={text}
                  onChange={(e) => setText(e.target.value)}
                />
              </div>
            </>
          ) : (
            <div>
              <label className="field-label" htmlFor="ds-path">
                File path (.json, .jsonl, or .csv)
              </label>
              <input
                id="ds-path"
                className="input"
                style={{ width: '100%', fontFamily: 'var(--font-mono)' }}
                placeholder="/path/to/data.json"
                value={filePath}
                onChange={(e) => setFilePath(e.target.value)}
              />
            </div>
          )}
        </div>

        <div className="modal-footer">
          <button type="button" className="btn" onClick={onClose} disabled={submitting}>
            Cancel
          </button>
          <button type="submit" className="btn btn-primary" disabled={submitting}>
            {submitting ? 'Importing…' : 'Import'}
          </button>
        </div>
      </form>
    </div>
  );
}
