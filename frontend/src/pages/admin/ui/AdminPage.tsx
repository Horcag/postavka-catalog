import { type FormEvent, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Database,
  RefreshCw,
  Shield,
  Sparkles,
  Trash2,
  UserCheck,
  UserPlus,
  UserX,
} from "lucide-react";
import { InspectButton } from "@/features/candidate-inspect";
import {
  ApiError,
  apiRequest,
  resolveAppUrl,
  type AdminUserCreateDTO,
  type AdminUserDTO,
  type AdminUserUpdateDTO,
  type LlmAuditDTO,
  type ServiceStatusDTO,
} from "@/shared/api";
import { useAuth } from "@/shared/auth";
import { checkStamp } from "@/shared/lib";
import { Badge, Button } from "@/shared/ui";

export function AdminPage() {
  const { user: currentUser } = useAuth();
  const queryClient = useQueryClient();

  const [newUsername, setNewUsername] = useState("");
  const [newDisplayName, setNewDisplayName] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newRole, setNewRole] = useState<"buyer" | "admin">("buyer");
  const [newLlmLimit, setNewLlmLimit] = useState(5);
  const [createError, setCreateError] = useState("");
  const [createSuccess, setCreateSuccess] = useState("");

  const [manualCandidateId, setManualCandidateId] = useState("prodexpo-378463");
  const [inspectNotice, setInspectNotice] = useState("");
  const [refreshNotice, setRefreshNotice] = useState("");

  const usersQuery = useQuery({
    queryKey: ["admin", "users"],
    queryFn: () => apiRequest<AdminUserDTO[]>("admin/users"),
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
    mutationFn: (id: number) => apiRequest<{ ok: boolean }>(`admin/users/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["admin", "users"] });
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
          ? "Фоновая очередь AI-проверки запущена."
          : "Фоновое обновление источников запущено.",
      );
      void queryClient.invalidateQueries({ queryKey: ["status"] });
    },
    onError: (err) => {
      setRefreshNotice(err instanceof ApiError ? err.detail : "Не удалось запустить обновление");
    },
  });

  const handleCreate = (event: FormEvent) => {
    event.preventDefault();
    createUserMutation.mutate({
      username: newUsername.trim(),
      displayName: newDisplayName.trim(),
      password: newPassword,
      role: newRole,
      dailyLlmLimit: newLlmLimit,
    });
  };

  const status = statusQuery.data;
  const users = usersQuery.data ?? [];
  const logs = logsQuery.data ?? [];
  const totalPromptTokens = logs.reduce((acc, row) => acc + row.promptTokens, 0);
  const totalCompletionTokens = logs.reduce((acc, row) => acc + row.completionTokens, 0);

  return (
    <section className="pt-6 space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 text-xs font-medium uppercase tracking-wider text-[var(--accent)]">
            <Shield className="h-3.5 w-3.5" />
            <span>Панель администратора</span>
          </div>
          <h1 className="mt-1 text-4xl font-semibold tracking-tight text-[var(--ink)]">Управление</h1>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <a
            href={resolveAppUrl("db-admin/")}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1.5 rounded-[3px] border border-[var(--control-rule)] bg-[var(--paper)] px-3 py-2 text-xs font-medium text-[var(--ink)] hover:bg-[var(--hover)]"
          >
            <Database className="h-3.5 w-3.5 text-[var(--accent)]" />
            <span>Открыть SQLAdmin (БД)</span>
          </a>
          <Button
            size="sm"
            variant="secondary"
            disabled={refreshMutation.isPending}
            onClick={() => refreshMutation.mutate("promotion")}
          >
            <Sparkles className="h-3.5 w-3.5 text-[var(--accent)]" />
            <span>Запустить очередь AI</span>
          </Button>
          <Button
            size="sm"
            variant="secondary"
            disabled={refreshMutation.isPending}
            onClick={() => refreshMutation.mutate("sources")}
          >
            <RefreshCw className="h-3.5 w-3.5" />
            <span>Обновить источники</span>
          </Button>
        </div>
      </div>

      {refreshNotice ? (
        <p className="rounded-[3px] border border-[var(--rule)] bg-[var(--paper)] px-3.5 py-2 text-xs text-[var(--ink)]">
          {refreshNotice}
        </p>
      ) : null}

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="rounded-[4px] border border-[var(--rule)] bg-[var(--paper)] p-4">
          <div className="text-xs text-[var(--mute)]">Поставщиков в каталоге</div>
          <div className="mt-1 text-2xl font-semibold">{status?.counts?.suppliers ?? "—"}</div>
          <div className="mt-0.5 text-[11px] text-[var(--mute)]">
            автоматически добавлено: {status?.counts?.automaticSuppliers ?? 0}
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

      {/* User Management */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <form
          onSubmit={handleCreate}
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
            <label className="block space-y-1">
              <span className="text-xs text-[var(--mute)]">Роль</span>
              <select
                value={newRole}
                onChange={(e) => setNewRole(e.target.value as "buyer" | "admin")}
                className="w-full rounded-[3px] border border-[var(--control-rule)] bg-[var(--paper)] px-2.5 py-1.5 text-sm"
              >
                <option value="buyer">Закупщик</option>
                <option value="admin">Админ</option>
              </select>
            </label>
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
                            onClick={() => deleteUserMutation.mutate(u.id)}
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
            <h2 className="text-sm font-semibold">Журнал проверок Luna AI (LangGraph)</h2>
            <p className="text-xs text-[var(--mute)]">
              Каждый вызов модели протоколируется с пользователем, моделью, токенами и вердиктом.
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
              onResult={(res) =>
                setInspectNotice(
                  `${res.candidateId}: ${res.status}${res.reason ? ` — ${res.reason}` : ""}`,
                )
              }
              onError={(msg) => setInspectNotice(msg)}
            />
          </div>
        </div>

        {inspectNotice ? (
          <p className="rounded-[3px] bg-[var(--canvas)] border border-[var(--rule)] px-3 py-2 text-xs">
            {inspectNotice}
          </p>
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
