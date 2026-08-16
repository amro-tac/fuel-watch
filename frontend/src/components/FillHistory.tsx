import { useEffect, useState } from "react";
import { api, fetchPhotoUrl } from "../api/client";
import type { Fill, FillRevision } from "../api/client";
import Modal from "./Modal";
import { useLanguage } from "../lib/LanguageContext";
import { fullDate, num } from "../lib/format";

/** The full life of one recorded fill.
 *
 *  Shows the odometer photo alongside the revisions, because the two
 *  questions a manager has here are the same question: is this number
 *  what the dash actually said, and has anyone changed it since.
 */
export default function FillHistory({ fill, onClose }: { fill: Fill; onClose: () => void }) {
  const { t, lang } = useLanguage();
  const [rows, setRows] = useState<FillRevision[]>([]);
  const [photoUrl, setPhotoUrl] = useState<string | null>(null);

  useEffect(() => {
    api.get<FillRevision[]>(`/fills/${fill.id}/history`).then(setRows).catch(() => setRows([]));
    if (fill.has_photo) {
      fetchPhotoUrl(fill.id).then(setPhotoUrl).catch(() => setPhotoUrl(null));
    }
    // Blob URLs are revoked on unmount so a long session doesn't leak
    // every photo the manager opened.
    return () => {
      setPhotoUrl((url) => {
        if (url) URL.revokeObjectURL(url);
        return null;
      });
    };
  }, [fill.id, fill.has_photo]);

  return (
    <Modal title={t.historyTitle} onClose={onClose} wide>
      <p className="mb-4 text-[13px] text-[var(--text-muted)]">{t.historySub}</p>

      <div className="mb-5 flex flex-wrap items-baseline gap-x-4 gap-y-1 rounded-md bg-[var(--diesel-wash)] px-4 py-3 text-sm">
        <span className="tnum text-lg font-semibold">{num(fill.liters, 1)} L</span>
        <span className="tnum text-[var(--text-secondary)]">{fill.truck_plate}</span>
        <span className="text-[var(--text-secondary)]">{fill.driver_name}</span>
        <span className="tnum text-[var(--text-muted)]">
          {fullDate(fill.filled_at, lang)}
        </span>
      </div>

      {fill.has_photo && (
        <div className="mb-5">
          <h3 className="mb-2 text-xs font-medium text-[var(--text-secondary)]">{t.photo}</h3>
          {photoUrl ? (
            <img
              src={photoUrl}
              alt={t.pumpPhoto}
              className="max-h-72 w-full rounded-md object-contain"
              style={{ outline: "1px solid rgba(0,0,0,0.1)", outlineOffset: "-1px" }}
            />
          ) : (
            <p className="text-xs text-[var(--text-muted)]">{t.loading}</p>
          )}
        </div>
      )}

      <h3 className="mb-2 text-xs font-medium text-[var(--text-secondary)]">{t.history}</h3>
      <ol className="space-y-3">
        {rows.map((r) => (
          <li
            key={r.revision}
            className="border-s-2 border-[var(--border-strong)] ps-3 text-[13px]"
          >
            <div className="flex flex-wrap items-baseline gap-2">
              <span className="font-medium">{t.changeType[r.change_type]}</span>
              <span className="tnum text-[11px] text-[var(--text-muted)]">
                {t.revisionLabel(r.revision)} · {fullDate(r.changed_at, lang)}
              </span>
              {r.changed_by && (
                <span className="ms-auto text-[11px] text-[var(--text-muted)]">
                  {r.changed_by}
                </span>
              )}
            </div>
            <div className="tnum mt-0.5 text-[var(--text-secondary)]">
              {String(r.snapshot.liters ?? "—")} L
              {r.snapshot.odometer_km ? ` · ${num(Number(r.snapshot.odometer_km))} km` : ""}
            </div>
            {r.reason && (
              <p className="mt-0.5 italic text-[var(--text-tertiary)]">{r.reason}</p>
            )}
          </li>
        ))}
      </ol>
    </Modal>
  );
}
