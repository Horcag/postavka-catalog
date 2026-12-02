import { type FormEvent, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Database,
  EyeOff,
  PlusCircle,
  RefreshCw,
  RotateCcw,
  Shield,
  Sparkles,
  Trash2,
  UserCheck,
  UserPlus,
  UserX,
} from "lucide-react";
import { supplierOriginBadge } from "@/entities/supplier";
import { InspectButton, InspectResultPanel } from "@/features/candidate-inspect";
import {
  ApiError,
  apiRequest,
  resolveAppUrl,
  type AdminSupplierCreateDTO,
  type AdminUserCreateDTO,
  type AdminUserDTO,
  type AdminUserUpdateDTO,
  type HiddenSupplierDTO,
  type LlmAuditDTO,
  type PromoteCandidateResponseDTO,
  type ServiceStatusDTO,
  type SupplierDTO,
} from "@/shared/api";
import { useAuth } from "@/shared/auth";
import { checkStamp } from "@/shared/lib";
import { Badge, Button, Select } from "@/shared/ui";

export interface AdminPageProps {
  suppliers: SupplierDTO[];
  onOpenSupplier: (supplier: SupplierDTO) => void;
  onOpenSupplierById: (supplierId: string) => void;
}

const ROLE_OPTIONS = [
  { value: "buyer", label: "Закупщик" },
  { value: "admin", label: "Администратор" },
];

function splitCommaList(value: string): string[] {
  return value
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

export function AdminPage({
  suppliers,
  onOpenSupplier,
  onOpenSupplierById,
}: AdminPageProps) {
  const { user: currentUser } = useAuth();
  const queryClient = useQueryClient();

  // User creation form state
  const [newUsername, setNewUsername] = useState("");
  const [newDisplayName, setNewDisplayName] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newRole, setNewRole] = useState<"buyer" | "admin">("buyer");
  const [newLlmLimit, setNewLlmLimit] = useState(5);
  const [createError, setCreateError] = useState("");
  const [createSuccess, setCreateSuccess] = useState("");

  // Manual supplier form state
  const [supName, setSupName] = useState("");
  const [supCity, setSupCity] = useState("");
  const [supCategories, setSupCategories] = useState("");
  const [supRegions, setSupRegions] = useState("");
  const [supProducts, setSupProducts] = useState("");
  const [supMinimum, setSupMinimum] = useState("");
  const [supPrice, setSupPrice] = useState("");
  const [supDelivery, setSupDelivery] = useState("");
  const [supDocuments, setSupDocuments] = useState("");
  const [supPhone, setSupPhone] = useState("");
  const [supEmail, setSupEmail] = useState("");
  const [supWebsite, setSupWebsite] = useState("");
  const [supNote, setSupNote] = useState("");
  const [supFeedback, setSupFeedback] = useState<{ tone: "ok" | "err"; text: string } | null>(null);

  // Luna manual inspection state
  const [manualCandidateId, setManualCandidateId] = useState("prodexpo-378463");
  const [manualInspectResult, setManualInspectResult] =
    useState<PromoteCandidateResponseDTO | null>(null);
  const [manualInspectError, setManualInspectError] = useState("");
  const [refreshNotice, setRefreshNotice] = useState("");

  const usersQuery = useQuery({
    queryKey: ["admin", "users"],
    queryFn: () => apiRequest<AdminUserDTO[]>("admin/users"),
  });

  const hiddenQuery = useQuery({
    queryKey: ["admin", "hidden-suppliers"],
    queryFn: () => apiRequest<HiddenSupplierDTO[]>("admin/hidden-suppliers"),
  });

  const logsQuery = useQuery({
    queryKey: ["admin", "llm-logs"],
    queryFn: () => apiRequest<LlmAuditDTO[]>("admin/llm-logs", { query: { limit: 40 } }),
  });

  const statusQuery = useQuery({
    queryKey: ["status"],
    queryFn: () => apiRequest<ServiceStatusDTO>("status"),
  });

  const createUserMutation = useMutation({
    mutationFn: (payload: AdminUserCreateDTO) =>
      apiRequest<AdminUserDTO>("admin/users", { method: "POST", body: payload }),
    onSuccess: (created) => {
      void queryClient.invalidateQueries({ queryKey: ["admin", "users"] });
      setNewUsername("");
      setNewDisplayName("");
      setNewPassword("");
      setCreateError("");
      setCreateSuccess(`Пользователь «${created.username}» создан.`);
    },
    onError: (err) => {
      setCreateSuccess("");
      setCreateError(err instanceof ApiError ? err.detail : "Ошибка создания пользователя");
    },
  });

  const updateUserMutation = useMutation({
    mutationFn: ({ id, patch }: { id: number; patch: AdminUserUpdateDTO }) =>
      apiRequest<AdminUserDTO>(`admin/users/${id}`, { method: "PATCH", body: patch }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["admin", "users"] });
    },
  });

  const deleteUserMutation = useMutation({
    mutationFn: (id: number) =>
      apiRequest<{ ok: boolean }>(`admin/users/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["admin", "users"] });
    },
  });

  const createSupplierMutation = useMutation({
    mutationFn: (payload: AdminSupplierCreateDTO) =>
      apiRequest<SupplierDTO>("admin/suppliers", { method: "POST", body: payload }),
    onSuccess: (created) => {
      void queryClient.invalidateQueries({ queryKey: ["catalog"] });
      setSupName("");
      setSupCity("");
      setSupCategories("");
      setSupRegions("");
      setSupProducts("");
      setSupMinimum("");
      setSupPrice("");
      setSupDelivery("");
      setSupDocuments("");
      setSupPhone("");
      setSupEmail("");
      setSupWebsite("");
      setSupNote("");
      setSupFeedback({
        tone: "ok",
        text: `Поставщик «${created.name}» добавлен в общий каталог.`,
      });
    },
    onError: (err) => {
      setSupFeedback({
        tone: "err",
        text: err instanceof ApiError ? err.detail : "Не удалось добавить поставщика",
      });
    },
  });

  const removeSupplierMutation = useMutation({
    mutationFn: (supplierId: string) =>
      apiRequest<{ action: string; supplierId: string }>(
        `admin/suppliers/${encodeURIComponent(supplierId)}`,
        { method: "DELETE" },
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["catalog"] });
      void queryClient.invalidateQueries({ queryKey: ["admin", "hidden-suppliers"] });
    },
  });

  const restoreSupplierMutation = useMutation({
    mutationFn: (supplierId: string) =>
      apiRequest<{ restored: boolean }>(
        `admin/suppliers/${encodeURIComponent(supplierId)}/restore`,
        { method: "POST" },
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["catalog"] });
      void queryClient.invalidateQueries({ queryKey: ["admin", "hidden-suppliers"] });
    },
  });

  const refreshMutation = useMutation({
    mutationFn: (mode: "promotion" | "sources") =>
      apiRequest<{ started: boolean; mode: string }>("admin/refresh", {
        method: "POST",
        query: { mode },
      }),
    onSuccess: (res) => {
      setRefreshNotice(
        res.mode === "promotion"
          ? "Фоновая очередь AI-проверки запущена (проверит до 2 новых участников Продэкспо через Luna AI)."
          : "Фоновое обновление 9 базовых источников и реестра Продэкспо запущено.",
      );
      void queryClient.invalidateQueries({ queryKey: ["status"] });
    },
    onError: (err) => {
      setRefreshNotice(err instanceof ApiError ? err.detail : "Не удалось запустить обновление");
    },
  });

  const handleCreateUser = (event: FormEvent) => {
    event.preventDefault();
    createUserMutation.mutate({
      username: newUsername.trim(),
      displayName: newDisplayName.trim(),
      password: newPassword,
      role: newRole,
      dailyLlmLimit: newLlmLimit,
    });
  };

  const handleCreateSupplier = (event: FormEvent) => {
    event.preventDefault();
    createSupplierMutation.mutate({
      name: supName.trim(),
      city: supCity.trim(),
      description: supNote.trim(),
      categories: splitCommaList(supCategories),
      regions: splitCommaList(supRegions),
      products: splitCommaList(supProducts),
      minimum: supMinimum.trim(),
      price: supPrice.trim(),
      delivery: supDelivery.trim(),
      documents: supDocuments.trim(),
      phone: supPhone.trim(),
      email: supEmail.trim(),
      website: supWebsite.trim(),
      sourceNote: supNote.trim(),
    });
  };

  const status = statusQuery.data;
  const users = usersQuery.data ?? [];
  const hiddenSuppliers = hiddenQuery.data ?? [];
  const logs = logsQuery.data ?? [];
  const totalPromptTokens = logs.reduce((acc, row) => acc + row.promptTokens, 0);
  const totalCompletionTokens = logs.reduce((acc, row) => acc + row.completionTokens, 0);

  return (
    <section className="pt-6 space-y-8">
      <div className="space-y-2">
        <div className="flex items-center gap-2 text-xs font-medium uppercase tracking-wider text-[var(--accent)]">
          <Shield className="h-3.5 w-3.5" />
          <span>Панель администратора</span>
        </div>
        <h1 className="text-4xl font-semibold tracking-tight text-[var(--ink)]">Управление</h1>
        <p className="max-w-3xl text-sm text-[var(--soft)]">
          Здесь можно создавать доступы и лимиты AI для закупщиков, вручную добавлять или скрывать
          поставщиков в каталоге, запускать фоновый сбор данных и проверять журнал работы Luna AI.
        </p>
      </div>

      {/* Action cards with clear explanations */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <div className="rounded-[4px] border border-[var(--rule)] bg-[var(--paper)] p-4 flex flex-col justify-between gap-3">
          <div>
            <div className="text-sm font-semibold text-[var(--ink)]">Очередь AI-проверки</div>
            <p className="mt-1 text-xs text-[var(--mute)]">
              Берёт до 2 непроверенных участников «Продэкспо» с сайтом и прогоняет их через
              LangGraph + GPT-6 Luna. При прохождении 5 критериев они сами попадают в каталог.
            </p>
          </div>
          <Button
            size="sm"
            variant="secondary"
            disabled={refreshMutation.isPending}
            onClick={() => refreshMutation.mutate("promotion")}
            className="self-start"
          >
            <Sparkles className="h-3.5 w-3.5 text-[var(--accent)]" />
            <span>Запустить очередь AI</span>
          </Button>
        </div>

        <div className="rounded-[4px] border border-[var(--rule)] bg-[var(--paper)] p-4 flex flex-col justify-between gap-3">
          <div>
            <div className="text-sm font-semibold text-[var(--ink)]">Обновление базовых сайтов</div>
            <p className="mt-1 text-xs text-[var(--mute)]">
              Внепланово перечитывает 9 базовых оптовых сайтов, PDF-прайсы и реестр «Продэкспо»
              (по таймеру это также происходит автоматически каждые 6 часов).
            </p>
          </div>
          <Button
            size="sm"
            variant="secondary"
            disabled={refreshMutation.isPending}
            onClick={() => refreshMutation.mutate("sources")}
            className="self-start"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            <span>Обновить источники</span>
          </Button>
        </div>

        <div className="rounded-[4px] border border-[var(--rule)] bg-[var(--paper)] p-4 flex flex-col justify-between gap-3">
          <div>
            <div className="text-sm font-semibold text-[var(--ink)]">Прямая БД (SQLAdmin)</div>
            <p className="mt-1 text-xs text-[var(--mute)]">
              Готовая CRUD-админка поверх SQLite (SQLModel): таблицы пользователей, заметок,
              добавленных/скрытых поставщиков и логов LLM. Доступна только админу.
            </p>
          </div>
          <a
            href={resolveAppUrl("db-admin/")}
            target="_blank"
            rel="noopener noreferrer"
            className="self-start inline-flex items-center gap-1.5 rounded-[3px] border border-[var(--control-rule)] bg-[var(--paper)] px-2.5 py-1.5 text-xs font-medium text-[var(--ink)] hover:bg-[var(--hover)]"
          >
            <Database className="h-3.5 w-3.5 text-[var(--accent)]" />
            <span>Открыть SQLAdmin (БД)</span>
          </a>
        </div>
      </div>

      {refreshNotice ? (
        <p className="rounded-[3px] border border-[var(--rule)] bg-[var(--paper)] px-3.5 py-2 text-xs text-[var(--ink)]">
          {refreshNotice}
        </p>
      ) : null}

      {/* Metrics */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="rounded-[4px] border border-[var(--rule)] bg-[var(--paper)] p-4">
          <div className="text-xs text-[var(--mute)]">Поставщиков в каталоге</div>
          <div className="mt-1 text-2xl font-semibold">{suppliers.length}</div>
          <div className="mt-0.5 text-[11px] text-[var(--mute)]">
            скрыто: {hiddenSuppliers.length} · авто (AI): {status?.counts?.automaticSuppliers ?? 0}
          </div>
        </div>
        <div className="rounded-[4px] border border-[var(--rule)] bg-[var(--paper)] p-4">
          <div className="text-xs text-[var(--mute)]">Кандидатов Продэкспо</div>
          <div className="mt-1 text-2xl font-semibold">{status?.counts?.candidates ?? "—"}</div>
          <div className="mt-0.5 text-[11px] text-[var(--mute)]">
            в очереди с сайтом: {status?.counts?.uncheckedPromotionProfiles ?? 0}
          </div>
        </div>
        <div className="rounded-[4px] border border-[var(--rule)] bg-[var(--paper)] p-4">
          <div className="text-xs text-[var(--mute)]">Пользователей</div>
          <div className="mt-1 text-2xl font-semibold">{users.length}</div>
          <div className="mt-0.5 text-[11px] text-[var(--mute)]">
            активных: {users.filter((u) => u.isActive).length}
          </div>
        </div>
        <div className="rounded-[4px] border border-[var(--rule)] bg-[var(--paper)] p-4">
          <div className="text-xs text-[var(--mute)]">Luna AI (LangGraph)</div>
          <div className="mt-1 text-lg font-semibold">
            {status?.llmConfigured ? "Активна" : "Не настроена"}
          </div>
          <div className="mt-0.5 text-[11px] text-[var(--mute)]">
            токены (журнал): {totalPromptTokens} in / {totalCompletionTokens} out
          </div>
        </div>
      </div>

      {/* Supplier Catalog Management */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <form
          onSubmit={handleCreateSupplier}
          className="rounded-[4px] border border-[var(--rule)] bg-[var(--paper)] p-5 space-y-3"
        >
          <div className="flex items-center gap-2 font-semibold text-sm">
            <PlusCircle className="h-4 w-4 text-[var(--accent)]" />
            <span>Добавить поставщика вручную</span>
          </div>
          <p className="text-xs text-[var(--mute)]">
            Карточка сразу появится в общем каталоге с пометкой «Добавлен админом».
          </p>
          <input
            type="text"
            required
            minLength={2}
            value={supName}
            onChange={(e) => setSupName(e.target.value)}
            placeholder="Название компании *"
            className="w-full rounded-[3px] border border-[var(--control-rule)] px-3 py-1.5 text-sm"
          />
          <div className="grid grid-cols-2 gap-2">
            <input
              type="text"
              value={supCity}
              onChange={(e) => setSupCity(e.target.value)}
              placeholder="Город базы"
              className="w-full rounded-[3px] border border-[var(--control-rule)] px-3 py-1.5 text-sm"
            />
            <input
              type="text"
              value={supWebsite}
              onChange={(e) => setSupWebsite(e.target.value)}
              placeholder="Сайт (https://...)"
              className="w-full rounded-[3px] border border-[var(--control-rule)] px-3 py-1.5 text-sm"
            />
          </div>
          <input
            type="text"
            value={supCategories}
            onChange={(e) => setSupCategories(e.target.value)}
            placeholder="Категории через запятую (напр. Овощи и зелень)"
            className="w-full rounded-[3px] border border-[var(--control-rule)] px-3 py-1.5 text-sm"
          />
          <input
            type="text"
            value={supProducts}
            onChange={(e) => setSupProducts(e.target.value)}
            placeholder="Товары через запятую (напр. Томаты, Огурцы)"
            className="w-full rounded-[3px] border border-[var(--control-rule)] px-3 py-1.5 text-sm"
          />
          <input
            type="text"
            value={supRegions}
            onChange={(e) => setSupRegions(e.target.value)}
            placeholder="Регионы доставки через запятую (Москва, МО)"
            className="w-full rounded-[3px] border border-[var(--control-rule)] px-3 py-1.5 text-sm"
          />
          <div className="grid grid-cols-2 gap-2">
            <input
              type="text"
              value={supMinimum}
              onChange={(e) => setSupMinimum(e.target.value)}
              placeholder="Мин. заказ (напр. от 15 000 ₽)"
              className="w-full rounded-[3px] border border-[var(--control-rule)] px-3 py-1.5 text-sm"
            />
            <input
              type="text"
              value={supPrice}
              onChange={(e) => setSupPrice(e.target.value)}
              placeholder="Пример цены"
              className="w-full rounded-[3px] border border-[var(--control-rule)] px-3 py-1.5 text-sm"
            />
          </div>
          <input
            type="text"
            value={supDelivery}
            onChange={(e) => setSupDelivery(e.target.value)}
            placeholder="Условия доставки"
            className="w-full rounded-[3px] border border-[var(--control-rule)] px-3 py-1.5 text-sm"
          />
          <div className="grid grid-cols-2 gap-2">
            <input
              type="text"
              value={supPhone}
              onChange={(e) => setSupPhone(e.target.value)}
              placeholder="Телефон"
              className="w-full rounded-[3px] border border-[var(--control-rule)] px-3 py-1.5 text-sm"
            />
            <input
              type="email"
              value={supEmail}
              onChange={(e) => setSupEmail(e.target.value)}
              placeholder="Email"
              className="w-full rounded-[3px] border border-[var(--control-rule)] px-3 py-1.5 text-sm"
            />
          </div>
          <input
            type="text"
            value={supDocuments}
            onChange={(e) => setSupDocuments(e.target.value)}
            placeholder="Документы / сертификаты"
            className="w-full rounded-[3px] border border-[var(--control-rule)] px-3 py-1.5 text-sm"
          />
          <input
            type="text"
            value={supNote}
            onChange={(e) => setSupNote(e.target.value)}
            placeholder="Источник или краткое описание"
            className="w-full rounded-[3px] border border-[var(--control-rule)] px-3 py-1.5 text-sm"
          />
          {supFeedback ? (
            <p
              className={`text-xs ${supFeedback.tone === "ok" ? "text-[#1c6b3a]" : "text-[var(--accent)]"}`}
            >
              {supFeedback.text}
            </p>
          ) : null}
          <Button
            type="submit"
            variant="primary"
            disabled={createSupplierMutation.isPending}
            className="w-full"
          >
            {createSupplierMutation.isPending ? "Сохраняем..." : "Добавить в каталог"}
          </Button>
        </form>

        <div className="lg:col-span-2 rounded-[4px] border border-[var(--rule)] bg-[var(--paper)] p-5 space-y-4 overflow-x-auto">
          <div>
            <h2 className="text-sm font-semibold">Управление поставщиками в каталоге ({suppliers.length})</h2>
            <p className="text-xs text-[var(--mute)]">
              Добавленных вручную поставщиков можно удалить полностью; автоматических поставщиков
              можно скрыть из каталога и при желании восстановить ниже.
            </p>
          </div>
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="border-y border-[var(--rule)] bg-[var(--table-head)] text-[var(--soft)]">
                <th className="py-2 px-2.5">Поставщик</th>
                <th className="py-2 px-2.5">Город</th>
                <th className="py-2 px-2.5">Источник</th>
                <th className="py-2 px-2.5 text-right">Действие</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--rule)]">
              {suppliers.map((s) => (
                <tr key={s.id}>
                  <td className="py-2 px-2.5">
                    <button
                      type="button"
                      onClick={() => onOpenSupplier(s)}
                      className="font-medium text-[var(--ink)] underline underline-offset-2 hover:text-[var(--accent)] cursor-pointer text-left"
                    >
                      {s.name}
                    </button>
                  </td>
                  <td className="py-2 px-2.5 text-[var(--soft)]">{s.city || "—"}</td>
                  <td className="py-2 px-2.5">
                    {(() => {
                      const origin = supplierOriginBadge(s);
                      return <Badge tone={origin.tone}>{origin.label}</Badge>;
                    })()}
                  </td>
                  <td className="py-2 px-2.5 text-right">
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={removeSupplierMutation.isPending}
                      onClick={() => {
                        const verb = s.acquisition === "manual" ? "Удалить" : "Скрыть";
                        if (window.confirm(`${verb} поставщика «${s.name}» из каталога?`)) {
                          removeSupplierMutation.mutate(s.id);
                        }
                      }}
                    >
                      {s.acquisition === "manual" ? (
                        <>
                          <Trash2 className="h-3.5 w-3.5 text-[var(--accent)]" />
                          <span>Удалить</span>
                        </>
                      ) : (
                        <>
                          <EyeOff className="h-3.5 w-3.5 text-[var(--mute)]" />
                          <span>Скрыть</span>
                        </>
                      )}
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>

          {hiddenSuppliers.length > 0 ? (
            <div className="border-t border-[var(--rule)] pt-3 space-y-2">
              <div className="text-xs font-semibold text-[var(--soft)]">
                Скрытые поставщики ({hiddenSuppliers.length})
              </div>
              <ul className="space-y-1.5 text-xs">
                {hiddenSuppliers.map((h) => (
                  <li
                    key={h.supplierId}
                    className="flex items-center justify-between gap-2 rounded-[3px] bg-[var(--canvas)] border border-[var(--rule)] px-3 py-1.5"
                  >
                    <span>
                      <strong>{h.supplierName}</strong>{" "}
                      <span className="text-[var(--mute)]">
                        (скрыл {h.hiddenBy}, {checkStamp(null, h.hiddenAt)})
                      </span>
                    </span>
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => restoreSupplierMutation.mutate(h.supplierId)}
                    >
                      <RotateCcw className="h-3 w-3" />
                      <span>Восстановить</span>
                    </Button>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      </div>

      {/* User Management */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <form
          onSubmit={handleCreateUser}
          className="rounded-[4px] border border-[var(--rule)] bg-[var(--paper)] p-5 space-y-3.5"
        >
          <div className="flex items-center gap-2 font-semibold text-sm">
            <UserPlus className="h-4 w-4 text-[var(--accent)]" />
            <span>Создать пользователя</span>
          </div>
          <label className="block space-y-1">
            <span className="text-xs text-[var(--mute)]">Логин (латиница, цифры, . _ -)</span>
            <input
              type="text"
              required
              minLength={2}
              value={newUsername}
              onChange={(e) => setNewUsername(e.target.value)}
              placeholder="например, buyer2"
              className="w-full rounded-[3px] border border-[var(--control-rule)] px-3 py-1.5 text-sm"
            />
          </label>
          <label className="block space-y-1">
            <span className="text-xs text-[var(--mute)]">Имя для отображения</span>
            <input
              type="text"
              value={newDisplayName}
              onChange={(e) => setNewDisplayName(e.target.value)}
              placeholder="Анна (отдел закупок)"
              className="w-full rounded-[3px] border border-[var(--control-rule)] px-3 py-1.5 text-sm"
            />
          </label>
          <label className="block space-y-1">
            <span className="text-xs text-[var(--mute)]">Пароль (от 6 символов)</span>
            <input
              type="password"
              required
              minLength={6}
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              className="w-full rounded-[3px] border border-[var(--control-rule)] px-3 py-1.5 text-sm"
            />
          </label>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1">
              <span className="block text-xs text-[var(--mute)]">Роль</span>
              <Select
                ariaLabel="Роль пользователя"
                searchable={false}
                value={newRole}
                options={ROLE_OPTIONS}
                onChange={(val) => setNewRole(val as "buyer" | "admin")}
              />
            </div>
            <label className="block space-y-1">
              <span className="text-xs text-[var(--mute)]">Лимит AI / сутки</span>
              <input
                type="number"
                min={0}
                max={500}
                value={newLlmLimit}
                onChange={(e) => setNewLlmLimit(Number(e.target.value))}
                className="w-full rounded-[3px] border border-[var(--control-rule)] px-2.5 py-1.5 text-sm"
              />
            </label>
          </div>

          {createError ? <p className="text-xs text-[var(--accent)]">{createError}</p> : null}
          {createSuccess ? <p className="text-xs text-[#1c6b3a]">{createSuccess}</p> : null}

          <Button
            type="submit"
            variant="primary"
            disabled={createUserMutation.isPending}
            className="w-full"
          >
            {createUserMutation.isPending ? "Создаём..." : "Создать доступ"}
          </Button>
        </form>

        <div className="lg:col-span-2 rounded-[4px] border border-[var(--rule)] bg-[var(--paper)] p-5 space-y-3 overflow-x-auto">
          <h2 className="text-sm font-semibold">Пользователи и активность</h2>
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="border-y border-[var(--rule)] bg-[var(--table-head)] text-[var(--soft)]">
                <th className="py-2 px-2.5">Пользователь</th>
                <th className="py-2 px-2.5">Роль</th>
                <th className="py-2 px-2.5">Избранное / Заметки</th>
                <th className="py-2 px-2.5">AI сегодня</th>
                <th className="py-2 px-2.5">Последний вход</th>
                <th className="py-2 px-2.5 text-right">Действия</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--rule)]">
              {users.map((u) => {
                const isSelf = u.id === currentUser?.id;
                return (
                  <tr key={u.id}>
                    <td className="py-2.5 px-2.5">
                      <div className="font-medium text-[var(--ink)]">{u.username}</div>
                      <div className="text-[11px] text-[var(--mute)]">{u.displayName}</div>
                    </td>
                    <td className="py-2.5 px-2.5">
                      <Badge tone={u.role === "admin" ? "accent" : "neutral"}>
                        {u.role === "admin" ? "Админ" : "Закупщик"}
                      </Badge>
                      {!u.isActive ? (
                        <Badge tone="warning" className="ml-1">
                          Отключён
                        </Badge>
                      ) : null}
                    </td>
                    <td className="py-2.5 px-2.5 text-[var(--soft)]">
                      ★ {u.favoritesCount} · ✎ {u.notesCount} · ⇄ {u.comparisonCount}
                    </td>
                    <td className="py-2.5 px-2.5">
                      {u.llmUsedToday} / {u.role === "admin" ? "∞" : u.dailyLlmLimit}
                    </td>
                    <td className="py-2.5 px-2.5 text-[var(--mute)]">
                      {checkStamp(null, u.lastLoginAt) || "Не входил"}
                    </td>
                    <td className="py-2.5 px-2.5 text-right">
                      {!isSelf ? (
                        <div className="inline-flex items-center gap-1">
                          <Button
                            size="sm"
                            variant="ghost"
                            title={u.isActive ? "Отключить доступ" : "Включить доступ"}
                            onClick={() =>
                              updateUserMutation.mutate({
                                id: u.id,
                                patch: { isActive: !u.isActive },
                              })
                            }
                          >
                            {u.isActive ? (
                              <UserX className="h-3.5 w-3.5" />
                            ) : (
                              <UserCheck className="h-3.5 w-3.5" />
                            )}
                          </Button>
                          <Button
                            size="sm"
                            variant="ghost"
                            title="Удалить пользователя"
                            onClick={() => {
                              if (
                                window.confirm(
                                  `Удалить пользователя «${u.username}» вместе с его заметками и избранным?`,
                                )
                              ) {
                                deleteUserMutation.mutate(u.id);
                              }
                            }}
                          >
                            <Trash2 className="h-3.5 w-3.5 text-[var(--accent)]" />
                          </Button>
                        </div>
                      ) : (
                        <span className="text-[11px] text-[var(--mute)]">вы</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* On-demand Luna Check + Audit Log */}
      <div className="rounded-[4px] border border-[var(--rule)] bg-[var(--paper)] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold">Журнал и ручная проверка Luna AI (LangGraph)</h2>
            <p className="text-xs text-[var(--mute)]">
              Укажите ID участника Продэкспо (например, <code>prodexpo-378463</code> — ИНСВИТ),
              чтобы сразу увидеть отчёт агента: какие страницы он открыл, что нашла Luna и какие
              критерии прошли.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="text"
              value={manualCandidateId}
              onChange={(e) => setManualCandidateId(e.target.value)}
              placeholder="prodexpo-378463"
              className="w-44 rounded-[3px] border border-[var(--control-rule)] px-2.5 py-1.5 text-xs"
            />
            <InspectButton
              candidateId={manualCandidateId.trim()}
              label="Проверить ID через Luna"
              onResult={(res) => {
                setManualInspectError("");
                setManualInspectResult(res);
              }}
              onError={(msg) => {
                setManualInspectResult(null);
                setManualInspectError(msg);
              }}
            />
          </div>
        </div>

        {manualInspectError ? (
          <p className="rounded-[3px] border border-[var(--accent)]/30 bg-[var(--blush)] px-3 py-2 text-xs text-[var(--accent)]">
            {manualInspectError}
          </p>
        ) : null}

        {manualInspectResult ? (
          <InspectResultPanel
            result={manualInspectResult}
            onOpenCatalogCard={onOpenSupplierById}
          />
        ) : null}

        {logs.length === 0 ? (
          <p className="text-xs text-[var(--mute)]">
            Записей о ручных AI-проверках пока нет. Нажмите «Проверить сайт (Luna AI)» в разделе
            «Найти ещё» или укажите ID участника выше.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="border-y border-[var(--rule)] bg-[var(--table-head)] text-[var(--soft)]">
                  <th className="py-2 px-2.5">Время</th>
                  <th className="py-2 px-2.5">Кто</th>
                  <th className="py-2 px-2.5">Кандидат</th>
                  <th className="py-2 px-2.5">Итог</th>
                  <th className="py-2 px-2.5">Модель / Статус</th>
                  <th className="py-2 px-2.5">Токены / Время</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--rule)]">
                {logs.map((row) => (
                  <tr key={row.id}>
                    <td className="py-2 px-2.5 whitespace-nowrap text-[var(--mute)]">
                      {checkStamp(null, row.createdAt)}
                    </td>
                    <td className="py-2 px-2.5 font-medium">{row.username}</td>
                    <td className="py-2 px-2.5">
                      <div>{row.candidateName || row.candidateId}</div>
                      <div className="text-[11px] text-[var(--mute)]">{row.candidateId}</div>
                    </td>
                    <td className="py-2 px-2.5">
                      <Badge
                        tone={
                          row.outcome === "accepted" || row.outcome === "reverified"
                            ? "success"
                            : "warning"
                        }
                      >
                        {row.outcome}
                      </Badge>
                      {row.reason ? (
                        <div className="mt-0.5 text-[11px] text-[var(--mute)] max-w-xs truncate">
                          {row.reason}
                        </div>
                      ) : null}
                    </td>
                    <td className="py-2 px-2.5">
                      <div>{row.model || "rules_only"}</div>
                      <div className="text-[11px] text-[var(--mute)]">{row.llmStatus}</div>
                    </td>
                    <td className="py-2 px-2.5 whitespace-nowrap text-[var(--soft)]">
                      {row.promptTokens}/{row.completionTokens} tok · {row.elapsedMs} ms
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  );
}
