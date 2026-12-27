"use client";
import { useEffect, useRef } from "react";

export function ConfirmDialog({ title, description, onCancel, onConfirm }: {
  title: string; description: string; onCancel: () => void; onConfirm: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => { if (dialog?.open) dialog.close(); };
  }, []);
  return <dialog ref={ref} className="confirm-dialog" aria-labelledby="dialog-title" aria-describedby="dialog-description"
    onCancel={e => { e.preventDefault(); onCancel(); }}>
    <h2 id="dialog-title" className="text-lg font-semibold">{title}</h2>
    <p id="dialog-description" className="mt-2 text-sm text-muted">{description}</p>
    <div className="mt-5 flex justify-end gap-2">
      <button className="ui-button" autoFocus onClick={onCancel}>Cancel</button>
      <button className="ui-button" onClick={onConfirm}>Archive record</button>
    </div>
  </dialog>;
}
