import React from 'react'

export default function Insights({ insight }) {
  return (
    <div className="panel">
      <h2>AI insight</h2>
      <div className="insight">{insight || 'Run analysis to get an insight.'}</div>
    </div>
  )
}
