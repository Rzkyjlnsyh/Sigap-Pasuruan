/** Konfigurasi tema Recharts terpusat berbasis CSS custom properties (otomatis adaptif Light/Dark). */
import type { CSSProperties } from 'react'

export const CHART_AXIS_TICK = {
  fontSize: 11,
  fill: 'var(--sk-chart-axis)',
}

export const CHART_AXIS_LINE = {
  stroke: 'var(--sk-chart-grid)',
}

export const CHART_TOOLTIP_STYLE: CSSProperties = {
  fontSize: 12,
  borderRadius: 12,
  backgroundColor: 'var(--sk-chart-tooltip-bg)',
  borderColor: 'var(--sk-chart-tooltip-border)',
  color: 'var(--sk-chart-tooltip-fg)',
  boxShadow: 'var(--sk-shadow-hi)',
}

export const CHART_TOOLTIP_LABEL: CSSProperties = {
  color: 'var(--sk-chart-tooltip-fg)',
  fontWeight: 600,
  marginBottom: 4,
}

export const CHART_TOOLTIP_ITEM: CSSProperties = {
  color: 'var(--sk-fg-2)',
}

export const CHART_CURSOR = {
  fill: 'var(--sk-chart-cursor)',
}
