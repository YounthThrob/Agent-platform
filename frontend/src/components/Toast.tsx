import { IconAlertTriangle, IconCheckCircle, IconX } from "./Icons";

export interface ToastItem {
  id: string;
  type: "success" | "error" | "info" | "warning";
  title: string;
  detail?: string;
}

interface ToastContainerProps {
  toasts: ToastItem[];
  onDismiss: (id: string) => void;
}

export function ToastContainer({ toasts, onDismiss }: ToastContainerProps) {
  if (toasts.length === 0) return null;

  return (
    <div className="toast-stack" aria-live="polite">
      {toasts.map((t) => (
        <div key={t.id} className={`toast toast-${t.type}`}>
          <div className="toast-icon">
            {t.type === "error" || t.type === "warning" ? (
              <IconAlertTriangle size={16} />
            ) : (
              <IconCheckCircle size={16} />
            )}
          </div>
          <div className="toast-content">
            <div className="toast-title">{t.title}</div>
            {t.detail && <div className="toast-detail">{t.detail}</div>}
          </div>
          <button className="icon-btn icon-btn-sm" onClick={() => onDismiss(t.id)} aria-label="关闭通知">
            <IconX size={14} />
          </button>
        </div>
      ))}
    </div>
  );
}
