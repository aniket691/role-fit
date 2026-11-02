import { useEffect, useState } from "react";

const CONFIRM_ORDER = [
  "full_name",
  "email",
  "phone",
  "linkedin_url",
  "portfolio_url",
  "city",
  "country",
  "salary_expectation",
  "currency",
  "work_authorization",
  "needs_visa_sponsorship",
  "notice_period_days",
  "cover_letter",
  "resume_text",
];

type ApplyConfirmModalProps = {
  open: boolean;
  session: any;
  submitting?: boolean;
  error?: string;
  onClose: () => void;
  onConfirm: (answers: Record<string, string>, saveAsDefaults: boolean) => void;
};

export default function ApplyConfirmModal({
  open,
  session,
  submitting = false,
  error = "",
  onClose,
  onConfirm,
}: ApplyConfirmModalProps) {
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [saveAsDefaults, setSaveAsDefaults] = useState(true);

  useEffect(() => {
    if (!session) return;
    const proposed = session.proposed_answers || {};
    const next: Record<string, string> = {};
    for (const key of CONFIRM_ORDER) {
      const value = proposed[key];
      next[key] = value == null ? "" : String(value);
    }
    setAnswers(next);
    setSaveAsDefaults(true);
  }, [session]);

  if (!open || !session) return null;

  const labels = session.field_labels || {};
  const needing = new Set(session.fields_needing_confirmation || []);
  const job = session.job || {};

  function update(key: string, value: string) {
    setAnswers((current) => ({ ...current, [key]: value }));
  }

  return (
    <div className="fixed inset-0 z-[80] flex items-center justify-center bg-black/40 p-4 backdrop-blur-sm">
      <div className="institutional-panel max-h-[90vh] w-full max-w-2xl overflow-y-auto p-6 shadow-xl">
        <div className="flex items-start justify-between gap-4">
          <div>
            <p className="label-caps text-primary">Confirm before autofill</p>
            <h3 className="mt-1 text-[22px] font-semibold tracking-tight">
              {job.title || "Application"} · {job.company || "Company"}
            </h3>
            <p className="mt-1 text-[13px] text-on-surface-variant">
              Review important fields. The extension will fill the external form — you still submit on the site.
            </p>
          </div>
          <button type="button" className="btn-secondary !px-3 !py-2" onClick={onClose} disabled={submitting}>
            Close
          </button>
        </div>

        <div className="mt-6 grid gap-4">
          {CONFIRM_ORDER.map((key) => {
            const isLong = key === "cover_letter" || key === "resume_text";
            const needs = needing.has(key);
            return (
              <label key={key} className="block space-y-1.5">
                <span className="label-caps inline-flex items-center gap-2">
                  {labels[key] || key}
                  {needs ? <span className="field-badge-review">Confirm</span> : null}
                </span>
                {isLong ? (
                  <textarea
                    className="input-field min-h-[120px] resize-y font-mono text-[12px]"
                    value={answers[key] || ""}
                    onChange={(event) => update(key, event.target.value)}
                  />
                ) : (
                  <input
                    className="input-field"
                    value={answers[key] || ""}
                    onChange={(event) => update(key, event.target.value)}
                  />
                )}
              </label>
            );
          })}
        </div>

        <label className="mt-4 flex items-center gap-2 text-[13px] text-on-surface-variant">
          <input
            type="checkbox"
            checked={saveAsDefaults}
            onChange={(event) => setSaveAsDefaults(event.target.checked)}
          />
          Save these as my default apply answers
        </label>

        {error ? <p className="mt-3 text-[13px] font-medium text-error">{error}</p> : null}

        <div className="mt-6 flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={onClose} disabled={submitting}>
            Cancel
          </button>
          <button
            type="button"
            className="btn-primary"
            disabled={submitting}
            onClick={() => onConfirm(answers, saveAsDefaults)}
          >
            {submitting ? "Opening..." : "Confirm & open posting"}
          </button>
        </div>
      </div>
    </div>
  );
}
