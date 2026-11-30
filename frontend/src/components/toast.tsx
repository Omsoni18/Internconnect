import { createContext, useCallback, useContext, useState, type ReactNode } from "react";

type Kind = "success" | "danger" | "info" | "warning";
interface Toast {
  id: number;
  kind: Kind;
  text: string;
}
const ToastContext = createContext<(text: string, kind?: Kind) => void>(() => {});

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const push = useCallback((text: string, kind: Kind = "success") => {
    const id = Date.now() + Math.random();
    setItems((x) => [...x, { id, kind, text }]);
    setTimeout(() => setItems((x) => x.filter((t) => t.id !== id)), 5000);
  }, []);
  const icon: Record<Kind, string> = {
    success: "check-circle-fill", danger: "exclamation-octagon-fill", info: "info-circle-fill", warning: "exclamation-triangle-fill",
  };
  return (
    <ToastContext.Provider value={push}>
      {children}
      <div className="toast-stack" role="status" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className={`alert alert-${t.kind} d-flex gap-2 align-items-start`}>
            <i className={`bi bi-${icon[t.kind]} mt-1`} />
            <div className="flex-grow-1">{t.text}</div>
            <button className="btn-close" aria-label="Dismiss" onClick={() => setItems((x) => x.filter((y) => y.id !== t.id))} />
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  return useContext(ToastContext);
}
