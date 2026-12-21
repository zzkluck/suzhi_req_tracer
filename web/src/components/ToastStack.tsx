import { Icon, type IconName } from './Icon';
import type { ToastTone } from '../state/workspace';

export interface ToastItem {
  id: number;
  message: string;
  detail?: string;
  tone: ToastTone;
}

const toneIcon: Record<ToastTone, IconName> = {
  info: 'info',
  success: 'check',
  warn: 'alertTriangle',
  error: 'alertOctagon',
};

interface ToastStackProps {
  toasts: ToastItem[];
  onDismiss: (id: number) => void;
}

export function ToastStack({ toasts, onDismiss }: ToastStackProps) {
  return (
    <div className="toast-stack" aria-live="polite" aria-atomic="false">
      {toasts.map((toast) => (
        <div key={toast.id} className={`toast toast-${toast.tone}`} role={toast.tone === 'error' ? 'alert' : 'status'}>
          <span className="toast-icon">
            <Icon name={toneIcon[toast.tone]} size={17} />
          </span>
          <div className="toast-body">
            <div className="toast-message">{toast.message}</div>
            {toast.detail && <div className="toast-detail">{toast.detail}</div>}
          </div>
          <button type="button" className="toast-close" onClick={() => onDismiss(toast.id)} aria-label="关闭通知">
            <Icon name="close" size={14} />
          </button>
          <span className="toast-timer" aria-hidden="true" />
        </div>
      ))}
    </div>
  );
}
