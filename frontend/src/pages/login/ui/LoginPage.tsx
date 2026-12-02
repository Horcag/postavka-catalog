import { type FormEvent, useState } from "react";
import { Lock, LogIn } from "lucide-react";
import { ApiError } from "@/shared/api";
import { useAuth } from "@/shared/auth";
import { Button } from "@/shared/ui";

export function LoginPage() {
  const { login } = useAuth();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setError("");
    setPending(true);
    try {
      await login(username.trim(), password);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Не удалось выполнить вход");
    } finally {
      setPending(false);
    }
  };

  return (
    <div className="min-h-screen bg-[var(--canvas)] flex flex-col justify-center px-4 py-12">
      <div className="mx-auto w-full max-w-md rounded-[4px] border border-[var(--strong-rule)] bg-[var(--paper)] p-7 sm:p-9 shadow-sm">
        <div className="flex items-center gap-3 pb-6 border-b border-[var(--rule)]">
          <img src="./mark.svg" alt="" className="h-8 w-8" />
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-[var(--ink)] leading-none">Поставка</h1>
            <p className="mt-1 text-xs text-[var(--mute)]">
              Закрытый каталог оптовых поставщиков продуктов
            </p>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="mt-6 space-y-4">
          <div className="space-y-1.5">
            <label htmlFor="login-username" className="block text-xs font-medium text-[var(--soft)]">
              Логин
            </label>
            <input
              id="login-username"
              type="text"
              autoComplete="username"
              required
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="Введите логин"
              className="w-full rounded-[3px] border border-[var(--control-rule)] bg-[var(--paper)] px-3 py-2 text-sm focus:outline-2 focus:outline-[var(--accent)]"
            />
          </div>

          <div className="space-y-1.5">
            <label htmlFor="login-password" className="block text-xs font-medium text-[var(--soft)]">
              Пароль
            </label>
            <input
              id="login-password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Введите пароль"
              className="w-full rounded-[3px] border border-[var(--control-rule)] bg-[var(--paper)] px-3 py-2 text-sm focus:outline-2 focus:outline-[var(--accent)]"
            />
          </div>

          {error ? (
            <p
              role="alert"
              className="rounded-[3px] border border-[var(--accent)]/30 bg-[var(--blush)] px-3 py-2 text-xs text-[var(--accent)]"
            >
              {error}
            </p>
          ) : null}

          <Button type="submit" variant="primary" disabled={pending} className="w-full py-2.5">
            <LogIn className="h-4 w-4" />
            <span>{pending ? "Выполняем вход..." : "Войти"}</span>
          </Button>
        </form>

        <div className="mt-6 flex items-start gap-2 border-t border-[var(--rule)] pt-4 text-xs text-[var(--mute)]">
          <Lock className="h-3.5 w-3.5 mt-0.5 shrink-0" />
          <p>
            Доступ защищён авторизацией. Ваши заметки, избранное и список сравнения сохраняются в
            личном аккаунте на сервере.
          </p>
        </div>
      </div>
    </div>
  );
}
