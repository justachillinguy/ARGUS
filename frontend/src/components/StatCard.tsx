import { ReactNode } from 'react'
import { Card } from './ui/Card'

type Props = { label: string; value: string | number; hint: string; icon: ReactNode }
export function StatCard({ label, value, hint, icon }: Props) {
  return <Card className="stat-card"><div className="stat-top"><span>{label}</span><div className="stat-icon">{icon}</div></div><strong>{value}</strong><small>{hint}</small></Card>
}
