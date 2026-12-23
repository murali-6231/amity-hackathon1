import React, { useState } from "react";
import { api } from "../api";
import type { CaseRecord } from "../types";
import { Button, Dialog, Field, InlineAlert, Input, Textarea } from "./ui";

interface Props {
  open: boolean;
  onClose: () => void;
  onCreated: (created: CaseRecord) => void;
}

export const CreateCaseModal: React.FC<Props> = ({ open, onClose, onCreated }) => {
  const [title, setTitle] = useState("");
  const [caseRef, setCaseRef] = useState("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleClose = () => {
    if (busy) return;
    setError(null);
    onClose();
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const created = await api.createCase({
        title: title.trim(),
        case_reference: caseRef.trim(),
        description: description.trim(),
      });
      setTitle("");
      setCaseRef("");
      setDescription("");
      onCreated(created);
      onClose();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Could not create investigation.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      open={open}
      onClose={handleClose}
      title="Create investigation"
      titleId="create-case-title"
      description="Each investigation stores its files, hashes, timeline, and reports separately on this computer."
      footer={
        <>
          <Button variant="secondary" onClick={handleClose} disabled={busy}>
            Cancel
          </Button>
          <Button
            type="submit"
            form="cw-create-case-form"
            variant="primary"
            loading={busy}
            disabled={!title.trim()}
            disabledReason="Enter a case name to create the investigation."
          >
            {busy ? "Creating…" : "Create investigation"}
          </Button>
        </>
      }
    >
      <form id="cw-create-case-form" onSubmit={handleSubmit} className="space-y-4">
        {error && <InlineAlert tone="contradiction">{error}</InlineAlert>}

        <Field id="cw-case-title" label="Case name" required>
          <Input
            id="cw-case-title"
            data-autofocus
            required
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="e.g. Storefront break-in investigation"
          />
        </Field>

        <Field id="cw-case-ref" label="Case reference" hint="Optional internal file or incident number.">
          <Input
            id="cw-case-ref"
            value={caseRef}
            onChange={(e) => setCaseRef(e.target.value)}
            placeholder="e.g. FIR-2026-4412"
          />
        </Field>

        <Field id="cw-case-notes" label="Notes" hint="Optional short summary of the investigation scope.">
          <Textarea
            id="cw-case-notes"
            rows={3}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Brief context about what is being examined…"
          />
        </Field>
      </form>
    </Dialog>
  );
};
