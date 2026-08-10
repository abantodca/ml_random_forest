/**
 * Red de seguridad de render: evita la pantalla en blanco si una pagina lanza.
 * Sigue siendo un componente de clase porque React 19 no expone todavia un
 * equivalente en hooks para `componentDidCatch`.
 */

import { Component, type ErrorInfo, type ReactNode } from 'react';

import { logger } from '@/core/logger';

interface Props {
  children: ReactNode;
}

interface State {
  error: Error | null;
}

export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    logger.error('Error no controlado en la UI: %s', error.message, info.componentStack);
  }

  private readonly handleReset = () => {
    this.setState({ error: null });
  };

  render(): ReactNode {
    const { error } = this.state;
    if (!error) return this.props.children;

    return (
      <div className="p-6">
        <div className="empty-state">
          <div className="empty-icon" aria-hidden="true">
            <span className="text-[var(--color-danger)]">!</span>
          </div>
          <div className="empty-title">Algo se rompió al renderizar esta página</div>
          <p className="empty-help">{error.message}</p>
          <button type="button" className="btn primary mt-4" onClick={this.handleReset}>
            Reintentar
          </button>
        </div>
      </div>
    );
  }
}
