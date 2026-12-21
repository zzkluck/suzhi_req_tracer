import { Component, type ErrorInfo, type ReactNode } from 'react';
import { createRoot } from 'react-dom/client';
import App from './App';
import './styles/index.css';

class RootErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state: { error: Error | null } = { error: null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    // Local-only diagnostic: never phones home. Kept in console for offline support.
    console.error('[TraceWeave] render error', error, info.componentStack);
  }

  render() {
    if (this.state.error) {
      return (
        <div className="boot-screen error-screen" role="alert">
          <div className="boot-grid" aria-hidden="true" />
          <div className="boot-card error-card">
            <div className="error-eyebrow mono">RENDER ERROR · 界面渲染异常</div>
            <h1 className="error-title">工作台遇到了未预期的问题</h1>
            <p className="error-text">{this.state.error.message || '未知渲染错误'}</p>
            <div className="error-help">
              <div><strong>模型文件没有被修改。</strong></div>
              <p>请点击下方按钮重新载入；若问题持续，请检查 trace-model.json 的结构是否与 traceweave/v1 契约一致。</p>
            </div>
            <button type="button" className="btn btn-primary btn-glow error-retry" onClick={() => window.location.reload()}>
              重新载入工作台
            </button>
            <div className="boot-foot">OFFLINE · 全部处理均在本机浏览器内完成</div>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

createRoot(document.getElementById('root')!).render(
  <RootErrorBoundary>
    <App />
  </RootErrorBoundary>,
);
