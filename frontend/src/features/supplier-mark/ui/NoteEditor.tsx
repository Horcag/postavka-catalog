import { useEffect, useState } from "react";
import { Check, Save } from "lucide-react";
import type { SupplierMarkDTO, SupplierStatusTag } from "@/shared/api";
import { Button } from "@/shared/ui";

export const STATUS_OPTIONS: { value: SupplierStatusTag; label: string }[] = [
  { value: "", label: "Без статуса" },
  { value: "shortlisted", label: "В шорт-листе" },
  { value: "contacted", label: "Запросили прайс" },
  { value: "rejected", label: "Не подошёл" },
];

export interface NoteEditorProps {
  supplierId: string;
  supplierName: string;
  mark?: SupplierMarkDTO;
  onSave: (patch: { note: string; statusTag: SupplierStatusTag }) => Promise<unknown>;
}

export function NoteEditor({ supplierId, supplierName, mark, onSave }: NoteEditorProps) {
  const [note, setNote] = useState(mark?.note ?? "");
  const [statusTag, setStatusTag] = useState<SupplierStatusTag>(mark?.statusTag ?? "");
  const [saving, setSaving] = useState(false);
  const [savedAt, setSavedAt] = useState<string>("");

  useEffect(() => {
    setNote(mark?.note ?? "");
    setStatusTag(mark?.statusTag ?? "");
    setSavedAt("");
  }, [supplierId, mark?.note, mark?.statusTag]);

  const dirty = note.trim() !== (mark?.note ?? "").trim() || statusTag !== (mark?.statusTag ?? "");

  const handleSave = async () => {
    setSaving(true);
    try {
      await onSave({ note, statusTag });
      setSavedAt("Сохранено в вашем аккаунте");
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="space-y-3 rounded-[4px] border border-[var(--rule)] bg-[var(--canvas)] p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-[var(--ink)]">Моя заметка и статус</h3>
        <select
          aria-label={`Статус поставщика ${supplierName}`}
          value={statusTag}
          onChange={(e) => setStatusTag(e.target.value as SupplierStatusTag)}
          className="rounded-[3px] border border-[var(--control-rule)] bg-[var(--paper)] px-2.5 py-1 text-xs font-medium"
        >
          {STATUS_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
      </div>
      <textarea
        rows={3}
        value={note}
        onChange={(e) => {
          setNote(e.target.value);
          setSavedAt("");
        }}
        placeholder="Что уточнить: например, цена партии с доставкой, условия отсрочки, контакт менеджера..."
        className="w-full rounded-[3px] border border-[var(--control-rule)] bg-[var(--paper)] px-3 py-2 text-sm leading-relaxed focus:outline-2 focus:outline-[var(--accent)]"
      />
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <span className="text-[var(--mute)]">
          {savedAt ? (
            <span className="inline-flex items-center gap-1 text-[#1c6b3a] font-medium">
              <Check className="h-3.5 w-3.5" />
              {savedAt}
            </span>
          ) : (
            "Заметки и избранное привязаны к вашему логину и доступны с любого устройства."
          )}
        </span>
        <Button size="sm" variant="primary" onClick={handleSave} disabled={saving || !dirty}>
          <Save className="h-3.5 w-3.5" />
          <span>{saving ? "Сохраняем..." : "Сохранить"}</span>
        </Button>
      </div>
    </section>
  );
}
