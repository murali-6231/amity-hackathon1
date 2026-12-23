import React, { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Database, FolderInput, Lock, Plus, ShieldAlert } from "lucide-react";
import { api } from "../api";
import { StatusPill, formatBytes } from "../components/StatusPill";
import type { DatasetDetail, DatasetItem } from "../types";

export const DatasetsPage: React.FC = () => {
  const [datasets, setDatasets] = useState<DatasetItem[]>([]);
  const [categories, setCategories] = useState<string[]>([]);
  const [catFilter, setCatFilter] = useState("all");
  const [trainFilter, setTrainFilter] = useState("all");
  const [selected, setSelected] = useState<DatasetDetail | null>(null);
  const [localPath, setLocalPath] = useState("");
  const [banner, setBanner] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [showCreate, setShowCreate] = useState(false);
  const [newName, setNewName] = useState("");
  const [newPublisher, setNewPublisher] = useState("");
  const [newCategory, setNewCategory] = useState("Multi-source investigations");
  const [newLicence, setNewLicence] = useState("");
  const [newTrainPerm, setNewTrainPerm] = useState("restricted");

  const load = async () => {
    const [cats, list] = await Promise.all([
      api.listDatasetCategories(),
      api.listDatasets({ category: catFilter, training_permitted: trainFilter }),
    ]);
    setCategories(cats);
    setDatasets(list);
  };

  useEffect(() => {
    load().catch(() => null);
  }, [catFilter, trainFilter]);

  const openDetail = async (id: string) => {
    setErrorMsg(null);
    const d = await api.getDatasetDetail(id);
    setSelected(d);
    setLocalPath(d.local_path || "");
  };

  const handleLocalImport = async () => {
    if (!selected || !localPath.trim()) return;
    setErrorMsg(null);
    setBanner(null);
    try {
      const updated = await api.importLocalDataset(selected.dataset_id, localPath.trim(), 200);
      setSelected(updated);
      setBanner(`Imported ${updated.file_count} local file(s) with SHA-256 verification.`);
      await load();
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : "Import failed.");
    }
  };

  const handleRequestDownload = async (id: string) => {
    setErrorMsg(null);
    const res = await api.requestDatasetDownload(id);
    setBanner(res.message);
    await load();
    if (selected?.dataset_id === id) await openDetail(id);
  };

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newName.trim() || !newPublisher.trim() || !newLicence.trim()) return;
    setErrorMsg(null);
    try {
      const created = await api.registerDataset({
        name: newName.trim(),
        publisher: newPublisher.trim(),
        category: newCategory,
        licence_name: newLicence.trim(),
        training_permitted: newTrainPerm,
        dataset_type: "synthetic",
      });
      setShowCreate(false);
      setNewName("");
      setNewPublisher("");
      setNewLicence("");
      await load();
      await openDetail(created.dataset_id);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not register dataset.");
    }
  };

  return (
    <div className="space-y-5">
      <div className="bg-[#141210] rounded-lg border border-[#26221C] p-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-[#F0ECE3] flex items-center gap-2">
            <Database className="w-5 h-5 text-[#C8A972]" />
            Forensic Dataset Library &amp; Licence Registry
          </h1>
          <p className="text-xs text-[#918878] mt-0.5">
            Track provenance, licences, training eligibility, and SHA-256 verification across all 12 forensic categories. Automatic remote downloads are disabled without approval.
          </p>
        </div>
        <button onClick={() => setShowCreate((v) => !v)} className="inline-flex items-center gap-1.5 px-4 py-2 rounded-md text-xs font-semibold bg-[#C8A972] hover:bg-[#D6BA86] text-[#120F0B]">
          <Plus className="w-4 h-4" />
          Register Dataset
        </button>
      </div>

      {banner && <div className="p-3 rounded-md bg-[#D99844]/10 border border-[#D99844]/40 text-xs text-[#E0B46C]">{banner}</div>}
      {errorMsg && <div className="p-3 rounded-md bg-[#C96862]/12 border border-[#C96862]/40 text-xs text-[#E09B97]">{errorMsg}</div>}

      {showCreate && (
        <form onSubmit={handleRegister} className="bg-[#141210] rounded-lg border border-[#26221C] p-5 grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
          <input value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="Dataset name *" required className="px-3 py-2 cw-input-dark" />
          <input value={newPublisher} onChange={(e) => setNewPublisher(e.target.value)} placeholder="Publisher / Author *" required className="px-3 py-2 cw-input-dark" />
          <select value={newCategory} onChange={(e) => setNewCategory(e.target.value)} className="px-3 py-2 cw-input-dark">
            {categories.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
          <input value={newLicence} onChange={(e) => setNewLicence(e.target.value)} placeholder="Licence (e.g. CC0 1.0, MIT) *" required className="px-3 py-2 cw-input-dark" />
          <select value={newTrainPerm} onChange={(e) => setNewTrainPerm(e.target.value)} className="px-3 py-2 cw-input-dark">
            <option value="allowed">Training Permitted: Allowed</option>
            <option value="restricted">Training Permitted: Restricted / Review Needed</option>
            <option value="prohibited">Training Permitted: Prohibited</option>
          </select>
          <button type="submit" className="px-4 py-2 rounded-lg bg-[#C8A972] hover:bg-[#D6BA86] text-[#120F0B] font-semibold">Save Registry Entry</button>
        </form>
      )}

      <div className="bg-[#141210] rounded-md border border-[#26221C] p-3 flex flex-wrap gap-3 text-xs">
        <select value={catFilter} onChange={(e) => setCatFilter(e.target.value)} className="px-3 py-1.5 cw-input-dark">
          <option value="all">All 12 Categories</option>
          {categories.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
        <select value={trainFilter} onChange={(e) => setTrainFilter(e.target.value)} className="px-3 py-1.5 cw-input-dark">
          <option value="all">All Training Licences</option>
          <option value="allowed">Training Allowed</option>
          <option value="restricted">Training Restricted</option>
          <option value="prohibited">Training Prohibited</option>
        </select>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <div className="lg:col-span-2 space-y-2.5">
          {datasets.map((d) => (
            <div
              key={d.dataset_id}
              onClick={() => openDetail(d.dataset_id)}
              className={`p-4 rounded-md border cursor-pointer transition ${
                selected?.dataset_id === d.dataset_id ? "bg-[#C8A972]/10 border-[#C8A972]/55" : "bg-[#141210] border-[#26221C] hover:border-[#383229]"
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="text-xs font-mono text-[#918878]">{d.dataset_id} · {d.category}</div>
                  <div className="text-sm font-semibold text-[#F0ECE3]">{d.name}</div>
                  <div className="text-xs text-[#918878]">{d.publisher} · {d.size_label}</div>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  <StatusPill status={d.training_permitted === "allowed" ? "Confirmed" : "Requires verification"} />
                  <StatusPill status={d.download_status === "local_imported" ? "Successfully analysed" : d.download_status} />
                </div>
              </div>
              <div className="mt-2 flex flex-wrap gap-3 text-[11px] text-[#B8B0A0]">
                <span>Licence: <b className="text-[#F0ECE3]">{d.licence_name}</b></span>
                <span>Privacy risk: <b className="text-[#F0ECE3]">{d.privacy_risk}</b></span>
                {d.file_count > 0 && <span>Imported: <b className="text-[#F0ECE3]">{d.file_count} files ({formatBytes(d.total_bytes)})</b></span>}
              </div>
            </div>
          ))}
        </div>

        <div className="bg-[#141210] rounded-lg border border-[#26221C] p-5 space-y-4 text-xs h-fit">
          {!selected ? (
            <p className="text-[#7A7164]">Select any dataset from the catalogue to inspect its licence, provenance, or import local verified files.</p>
          ) : (
            <>
              <div>
                <div className="font-mono text-[11px] text-[#D8BC88]">{selected.dataset_id}</div>
                <div className="text-sm font-bold text-[#F0ECE3] mt-0.5">{selected.name}</div>
                <p className="text-[#918878] mt-1">{selected.notes}</p>
              </div>
              <div className="p-3 rounded-md bg-[#100F0D] border border-[#26221C] space-y-1 text-[#B8B0A0]">
                <div><b className="text-[#F0ECE3]">Licence:</b> {selected.licence_name}</div>
                <div><b className="text-[#F0ECE3]">Commercial:</b> {selected.commercial_permitted} · <b className="text-[#F0ECE3]">Training:</b> {selected.training_permitted}</div>
                <div><b className="text-[#F0ECE3]">Formats:</b> {selected.formats.join(", ") || "Mixed"}</div>
                {selected.source_url && <div className="break-all"><b className="text-[#F0ECE3]">Source:</b> {selected.source_url}</div>}
              </div>

              <div className="space-y-2 pt-2 border-t border-[#26221C]">
                <div className="font-semibold text-[#F0ECE3] flex items-center gap-1.5">
                  <FolderInput className="w-4 h-4 text-[#C8A972]" />
                  Import Already-Local Folder / File
                </div>
                <input value={localPath} onChange={(e) => setLocalPath(e.target.value)} placeholder="e.g. C:\path\to\local\samples" className="w-full px-3 py-2 font-mono text-[11px] cw-input-dark" />
                <div className="flex gap-2">
                  <button onClick={handleLocalImport} disabled={!localPath.trim()} className="flex-1 py-2 rounded-lg bg-[#C8A972] hover:bg-[#D6BA86] text-[#120F0B] font-semibold disabled:opacity-50">
                    Verify SHA-256 &amp; Import
                  </button>
                  <button onClick={() => handleRequestDownload(selected.dataset_id)} className="px-3 py-2 rounded-lg bg-[#D99844]/12 hover:bg-[#D99844]/20 text-[#E0B46C] border border-[#D99844]/35 font-medium inline-flex items-center gap-1">
                    <Lock className="w-3.5 h-3.5" />
                    Request Download
                  </button>
                </div>
              </div>

              {selected.files.length > 0 && (
                <div className="space-y-1.5 pt-2 border-t border-[#26221C]">
                  <div className="font-semibold text-[#F0ECE3]">Imported Files ({selected.files.length})</div>
                  <div className="max-h-48 overflow-y-auto divide-y divide-[#1E1B16] border border-[#26221C] rounded-lg bg-[#090807]">
                    {selected.files.map((f) => (
                      <div key={f.file_id} className="p-2 flex items-center justify-between gap-2 text-[11px]">
                        <div className="min-w-0">
                          <div className="font-medium text-[#F0ECE3] truncate">{f.relative_path}</div>
                          <div className="font-mono text-[#918878] truncate">{f.sha256_hash.slice(0, 16)}... · {f.detected_format}</div>
                        </div>
                        {f.error_message ? <AlertTriangle className="w-3.5 h-3.5 text-[#D99844] shrink-0" /> : <CheckCircle2 className="w-3.5 h-3.5 text-[#8FC4A5] shrink-0" />}
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {selected.failed_files.length > 0 && (
                <div className="p-2.5 rounded-lg bg-[#D99844]/10 border border-[#D99844]/35 text-[11px] text-[#E0B46C]">
                  <div className="font-semibold flex items-center gap-1"><ShieldAlert className="w-3.5 h-3.5" /> Limited / Failed Files ({selected.failed_files.length})</div>
                  {selected.failed_files.slice(0, 5).map((ff, i) => (
                    <div key={i} className="truncate mt-0.5">{ff.file}: {ff.status}</div>
                  ))}
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
};
