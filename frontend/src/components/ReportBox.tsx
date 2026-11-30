import { useState } from "react";
import { api } from "../lib/api";
import { useMeta } from "../lib/meta";
import { SelectField, TextArea } from "./fields";
import { useToast } from "./toast";

export default function ReportBox({ endpoint, what }: { endpoint: string; what: string }) {
  const { meta } = useMeta();
  const toast = useToast();
  const [reason, setReason] = useState("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  if (done) return <div className="small text-success"><i className="bi bi-check2" /> Report submitted. Thank you.</div>;
  return (
    <details>
      <summary className="small text-danger">Report this {what}</summary>
      <form
        className="mt-2"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          try {
            const r = await api(endpoint, { body: { reason, description } });
            toast(r.detail);
            setDone(true);
          } catch (err: any) {
            toast(err.message, "danger");
          } finally {
            setBusy(false);
          }
        }}
      >
        <SelectField label="Reason" value={reason} onChange={setReason} options={meta?.choices.report_reason || []} empty="Choose a reason" required />
        <TextArea label="Details" value={description} onChange={setDescription} rows={3} required placeholder="Tell us what's wrong. Our team reviews every report." />
        <button className="btn btn-outline-danger btn-sm" disabled={busy || !reason || !description.trim()}>Submit report</button>
      </form>
    </details>
  );
}
