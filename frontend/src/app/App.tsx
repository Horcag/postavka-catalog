import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { HelpCircle, Loader2, LogOut, Shield, User } from "lucide-react";
import {
  DEFAULT_CATALOG_FILTER,
  SupplierDialog,
  type CatalogFilter,
} from "@/entities/supplier";
import {
  CompareButton,
  FavoriteButton,
  NoteEditor,
  useSupplierMarks,
} from "@/features/supplier-mark";
import { AdminPage } from "@/pages/admin";
import { CatalogPage } from "@/pages/catalog";
import { ComparePage } from "@/pages/compare";
import { DiscoverPage } from "@/pages/discover";
import { LoginPage } from "@/pages/login";
import { apiRequest, type CatalogResponseDTO, type SupplierDTO } from "@/shared/api";
import { useAuth } from "@/shared/auth";
import { cn, formattedDate } from "@/shared/lib";
import { Modal } from "@/shared/ui";

type TabId = "catalog" | "discover" | "compare" | "admin";

function parseHash(): { tab: TabId; supplierId: string | null } {
  const hash = window.location.hash;
  if (hash.startsWith("#supplier/")) {
    return { tab: "catalog", supplierId: hash.slice("#supplier/".length) || null };
  }
  if (hash === "#compare") return { tab: "compare", supplierId: null };
  if (hash === "#discover") return { tab: "discover", supplierId: null };
  if (hash === "#admin") return { tab: "admin", supplierId: null };
  return { tab: "catalog", supplierId: null };
}

function Workspace() {
  const { user, logout } = useAuth();
  const initial = parseHash();
  const [tab, setTab] = useState<TabId>(initial.tab);
  const [openSupplierId, setOpenSupplierId] = useState<string | null>(initial.supplierId);
  const [filter, setFilter] = useState<CatalogFilter>(DEFAULT_CATALOG_FILTER);
  const [discoverInitialQuery, setDiscoverInitialQuery] = useState("");
  const [aboutOpen, setAboutOpen] = useState(false);

  const catalogQuery = useQuery({
    queryKey: ["catalog"],
    queryFn: () => apiRequest<CatalogResponseDTO>("catalog"),
    staleTime: 60_000,
  });

  const {
    marks,
    favoriteIds,
    comparisonIds,
    updateMark,
    clearComparison,
  } = useSupplierMarks(Boolean(user));

  const suppliers = useMemo(() => catalogQuery.data?.suppliers ?? [], [catalogQuery.data]);
  const openSupplier = useMemo(
    () => (openSupplierId ? (suppliers.find((s) => s.id === openSupplierId) ?? null) : null),
    [suppliers, openSupplierId],
  );

  useEffect(() => {
    const onHashChange = () => {
      const parsed = parseHash();
      if (parsed.supplierId) {
        setOpenSupplierId(parsed.supplierId);
      } else {
        setOpenSupplierId(null);
        setTab(parsed.tab);
      }
    };
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  const navigateTab = (next: TabId) => {
    setOpenSupplierId(null);
    setTab(next);
    window.history.replaceState(null, "", `#${next}`);
  };

  const handleOpenSupplier = (supplier: SupplierDTO) => {
    setOpenSupplierId(supplier.id);
    window.history.pushState(null, "", `#supplier/${supplier.id}`);
  };

  const handleOpenSupplierById = (supplierId: string) => {
    setOpenSupplierId(supplierId);
    window.history.pushState(null, "", `#supplier/${supplierId}`);
  };

  const handleCloseSupplier = () => {
    setOpenSupplierId(null);
    window.history.replaceState(null, "", `#${tab}`);
  };

  const toggleFavorite = (supplierId: string) => {
    const current = Boolean(marks[supplierId]?.isFavorite);
    void updateMark(supplierId, { isFavorite: !current });
  };

  const toggleCompare = (supplierId: string) => {
    const current = Boolean(marks[supplierId]?.inComparison);
    void updateMark(supplierId, { inComparison: !current });
  };

  const editionDate = formattedDate(catalogQuery.data?.updatedAt);
  const isAdmin = user?.role === "admin";

  return (
    <div className="min-h-screen flex flex-col bg-[var(--canvas)]">
      <header className="sticky top-0 z-20 border-b border-[var(--rule)] bg-[var(--paper)]">
        <div className="mx-auto flex max-w-[1504px] flex-wrap items-center justify-between gap-4 px-5 sm:px-8 min-h-[60px]">
          <div className="flex items-center gap-6 sm:gap-10">
            <button
              type="button"
              onClick={() => navigateTab("catalog")}
              className="inline-flex items-center gap-2 cursor-pointer"
            >
              <img src="./mark.svg" alt="" className="h-7 w-7" />
              <span className="text-2xl font-bold tracking-tight text-[var(--ink)]">Поставка</span>
            </button>

            <nav className="flex items-stretch gap-5 sm:gap-7" aria-label="Основная навигация">
              {(
                [
                  { id: "catalog", label: "Каталог" },
                  { id: "discover", label: "Найти ещё" },
                  { id: "compare", label: "Сравнение", count: comparisonIds.size },
                  ...(isAdmin ? [{ id: "admin" as const, label: "Админка" }] : []),
                ] as { id: TabId; label: string; count?: number }[]
              ).map((item) => {
                const active = tab === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => navigateTab(item.id)}
                    aria-current={active ? "page" : undefined}
                    className={cn(
                      "relative inline-flex items-center gap-1.5 py-4 text-sm font-medium transition-colors cursor-pointer",
                      active ? "text-[var(--ink)]" : "text-[var(--mute)] hover:text-[var(--ink)]",
                    )}
                  >
                    {item.id === "admin" ? <Shield className="h-3.5 w-3.5 text-[var(--accent)]" /> : null}
                    <span>{item.label}</span>
                    {typeof item.count === "number" ? (
                      <span
                        className={cn(
                          "inline-grid place-items-center min-w-[20px] h-[20px] px-1 rounded-[3px] border text-[11px]",
                          item.count > 0
                            ? "border-[var(--accent)] text-[var(--accent)]"
                            : "border-[var(--rule)] text-[var(--mute)]",
                        )}
                      >
                        {item.count}
                      </span>
                    ) : null}
                    {active ? (
                      <span className="absolute inset-x-0 -bottom-px h-[3px] bg-[var(--mark)]" />
                    ) : null}
                  </button>
                );
              })}
            </nav>
          </div>

          <div className="flex items-center gap-4 text-xs text-[var(--mute)] py-2">
            {editionDate ? (
              <span className="hidden lg:inline">
                Снимок от <strong className="font-medium text-[var(--ink)]">{editionDate}</strong>
              </span>
            ) : null}
            <button
              type="button"
              onClick={() => setAboutOpen(true)}
              className="inline-flex items-center gap-1 text-[var(--soft)] hover:text-[var(--ink)] transition-colors cursor-pointer"
            >
              <HelpCircle className="h-3.5 w-3.5 text-[var(--mute)]" />
              <span>О сервисе</span>
            </button>
            <div className="flex items-center gap-1.5 text-[var(--ink)] font-medium">
              <User className="h-3.5 w-3.5 text-[var(--mute)]" />
              <span>{user?.displayName || user?.username}</span>
            </div>
            <button
              type="button"
              onClick={() => void logout()}
              className="inline-flex items-center gap-1 text-[var(--soft)] underline underline-offset-2 hover:text-[var(--accent)] cursor-pointer"
            >
              <LogOut className="h-3.5 w-3.5" />
              <span>Выйти</span>
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-[1504px] flex-1 px-5 sm:px-8 pb-16">
        {catalogQuery.isLoading ? (
          <div className="flex items-center gap-2 py-16 text-sm text-[var(--soft)]">
            <Loader2 className="h-4 w-4 animate-spin" />
            <span>Загружаем каталог поставщиков...</span>
          </div>
        ) : catalogQuery.isError ? (
          <div className="py-16 text-sm text-[var(--accent)]">
            Не удалось загрузить каталог. Попробуйте обновить страницу.
          </div>
        ) : tab === "catalog" ? (
          <CatalogPage
            suppliers={suppliers}
            filter={filter}
            onFilterChange={setFilter}
            marks={marks}
            favoriteIds={favoriteIds}
            comparisonIds={comparisonIds}
            onToggleFavorite={toggleFavorite}
            onToggleCompare={toggleCompare}
            onOpenSupplier={handleOpenSupplier}
            onOpenCompare={() => navigateTab("compare")}
            onGoDiscover={(q) => {
              setDiscoverInitialQuery(q);
              navigateTab("discover");
            }}
          />
        ) : tab === "compare" ? (
          <ComparePage
            suppliers={suppliers}
            marks={marks}
            comparisonIds={comparisonIds}
            onRemove={toggleCompare}
            onClearAll={() => void clearComparison()}
            onOpenSupplier={handleOpenSupplier}
            onGoCatalog={() => navigateTab("catalog")}
          />
        ) : tab === "discover" ? (
          <DiscoverPage
            initialQuery={discoverInitialQuery}
            suppliers={suppliers}
            onOpenSupplier={handleOpenSupplier}
            onOpenSupplierById={handleOpenSupplierById}
          />
        ) : isAdmin ? (
          <AdminPage
            suppliers={suppliers}
            onOpenSupplier={handleOpenSupplier}
            onOpenSupplierById={handleOpenSupplierById}
          />
        ) : null}
      </main>

      <SupplierDialog
        supplier={openSupplier}
        filter={filter}
        onClose={handleCloseSupplier}
        headerActions={
          openSupplier ? (
            <>
              <FavoriteButton
                active={Boolean(marks[openSupplier.id]?.isFavorite)}
                supplierName={openSupplier.name}
                onToggle={() => toggleFavorite(openSupplier.id)}
              />
              <CompareButton
                active={Boolean(marks[openSupplier.id]?.inComparison)}
                supplierName={openSupplier.name}
                onToggle={() => toggleCompare(openSupplier.id)}
              />
            </>
          ) : null
        }
        noteSection={
          openSupplier ? (
            <NoteEditor
              supplierId={openSupplier.id}
              supplierName={openSupplier.name}
              mark={marks[openSupplier.id]}
              onSave={(patch) => updateMark(openSupplier.id, patch)}
            />
          ) : null
        }
      />

      <Modal open={aboutOpen} title="Как устроен сервис" onClose={() => setAboutOpen(false)}>
        <div className="space-y-5 text-sm">
          <p className="text-[var(--soft)] leading-relaxed">
            «Поставка» объединяет регулярный автоматический сбор проверенных оптовых сайтов, реестр
            участников выставки «Продэкспо» и AI-проверку кандидатов с дословной сверкой цитат.
          </p>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
            <div className="rounded-[4px] border border-[var(--rule)] bg-[var(--canvas)] p-4 space-y-1.5">
              <div className="font-semibold text-[var(--ink)]">1. Базовый каталог (Автосбор 6 ч)</div>
              <p className="text-[var(--soft)] leading-relaxed">
                9 проверенных оптовых поставщиков обновляются по расписанию каждые 6 часов: цены,
                PDF-прайсы, договоры, ассортимент и доставка привязаны к ссылкам и датам сверки.
              </p>
            </div>
            <div className="rounded-[4px] border border-[var(--rule)] bg-[var(--canvas)] p-4 space-y-1.5">
              <div className="font-semibold text-[var(--ink)]">2. «Найти ещё» + Luna AI</div>
              <p className="text-[var(--soft)] leading-relaxed">
                Реестр ~1 000 российских пищевых участников «Продэкспо». При проверке агент
                LangGraph + GPT-6 Luna читает сайт компании, сверяет каждую цитату с текстом
                страницы и при прохождении 5 критериев сам добавляет карточку в общий каталог.
              </p>
            </div>
            <div className="rounded-[4px] border border-[var(--rule)] bg-[var(--canvas)] p-4 space-y-1.5">
              <div className="font-semibold text-[var(--ink)]">3. Личные заметки и избранное</div>
              <p className="text-[var(--soft)] leading-relaxed">
                Избранное (★), список сравнения, статус переговоров и заметки сохраняются на
                сервере отдельно для каждого логина — другой пользователь их не видит.
              </p>
            </div>
            <div className="rounded-[4px] border border-[var(--rule)] bg-[var(--canvas)] p-4 space-y-1.5">
              <div className="font-semibold text-[var(--ink)]">4. Роли Закупщик и Админ</div>
              <p className="text-[var(--soft)] leading-relaxed">
                Закупщик ищет и сравнивает поставщиков, ведёт заметки и запускает AI-проверки в
                рамках суточной квоты. Админ управляет пользователями, добавляет и скрывает
                поставщиков, запускает очереди сбора и видит журнал Luna AI.
              </p>
            </div>
          </div>
        </div>
      </Modal>
    </div>
  );
}

export function App() {
  const { authenticated, isLoading } = useAuth();

  if (isLoading) {
    return (
      <div className="min-h-screen bg-[var(--canvas)] flex items-center justify-center gap-2 text-sm text-[var(--soft)]">
        <Loader2 className="h-4 w-4 animate-spin" />
        <span>Проверяем сессию...</span>
      </div>
    );
  }

  return authenticated ? <Workspace /> : <LoginPage />;
}
