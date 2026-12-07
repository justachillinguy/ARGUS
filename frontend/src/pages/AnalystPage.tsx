import { FormEvent, useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { AlertTriangle, ArrowUp, BrainCircuit, FileSearch, Lightbulb, SearchCheck, Sparkles } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { api, Investigation } from '../lib/api'
import { Card } from '../components/ui/Card'
import { Badge } from '../components/ui/Badge'
import { Button } from '../components/ui/Button'
import { AIModePanel } from '../components/AIModePanel'

export function AnalystPage() {
  const navigate = useNavigate()
  const [selected, setSelected] = useState('')
  const [question, setQuestion] = useState('Correlate all findings, competing hypotheses, contradictions, and recommended pivots.')
  const [answer, setAnswer] = useState<any>(null)
  const { data } = useQuery({ queryKey: ['investigations'], queryFn: () => api<{items: Investigation[]}>('/api/v1/investigations') })
  const id = selected || String(data?.items?.[0]?.id || '')
  const ask = useMutation({ mutationFn: (q: string) => api<any>(`/api/v1/investigations/${id}/analyst`, { method: 'POST', body: JSON.stringify({ question: q }) }), onSuccess: setAnswer })
  const submit = (event: FormEvent) => { event.preventDefault(); if (id && question.trim()) ask.mutate(question.trim()) }
  const crossMatches = answer?.correlations?.cross_investigation_matches || []
  const hypotheses = answer?.hypotheses || []
  const contradictions = answer?.contradictions || []
  const proposedActions = answer?.proposed_actions || []

  return <div className="page-stack">
    <div className="page-heading"><div><div className="eyebrow">EVIDENCE-BOUND ANALYSIS</div><h1>AI analyst</h1><p>Context-aware investigation assistant with evidence citations, competing hypotheses, contradiction analysis, and policy-gated pivots.</p></div><div className="ai-chip"><Sparkles size={14}/> ARGUS ANALYST</div></div>
    <Card className="analyst-scope"><div className="scope-icon"><BrainCircuit size={20}/></div><div className="scope-select"><b>Investigation context</b><span>Grounds every response in entities, graph relationships, contradictions, timeline changes, and source reliability.</span><select className="input" value={id} onChange={(e) => { setSelected(e.target.value); setAnswer(null) }}><option value="">Select an investigation</option>{data?.items.map((item) => <option value={item.id} key={item.id}>{item.title} — {item.target}</option>)}</select></div></Card>
    {id && <AIModePanel investigationId={Number(id)}/>}
    <div className="analyst-workspace">
      <div className="analyst-welcome"><div className="analyst-orb"><BrainCircuit size={25}/></div><div><h2>Evidence first. Hypotheses clearly separated from fact.</h2><p>Collected external content is treated as untrusted data. Optional OpenAI-compatible, Anthropic, or Ollama LLMs are configured in backend/.env.</p></div></div>
      <div className="suggestion-row">
        {[
          'Correlate everything and show cross-investigation links',
          'What evidence contradicts current hypotheses?',
          'Generate competing hypotheses and missing evidence',
          'What has changed in the timeline?',
          'What breaches or security risks exist?',
          'What pivots should I run next?',
        ].map((item) => <button key={item} onClick={() => setQuestion(item)}>{item}</button>)}
      </div>

      {answer && <Card className="answer-card">
        <div className="answer-heading"><span><Sparkles size={15}/> ANALYSIS RESPONSE</span><small>{String(answer.provider || '').replace(/-/g, ' ')}</small></div>
        <div className="answer-content">{answer.answer}</div>
        {hypotheses.length > 0 && <div className="analyst-cards-block">
          <b><Lightbulb size={13}/> Competing hypotheses ({hypotheses.length})</b>
          <div className="corr-list">{hypotheses.slice(0, 4).map((h: any) => <div key={h.id} className="corr-item"><code>{h.title} ({Math.round(h.confidence * 100)}%)</code><small>{h.description}</small></div>)}</div>
        </div>}
        {contradictions.length > 0 && <div className="analyst-cards-block">
          <b><AlertTriangle size={13}/> Contradictions ({contradictions.length})</b>
          <div className="corr-list">{contradictions.slice(0, 4).map((c: any) => <div key={c.id} className="corr-item"><code>[{c.severity}] {c.title}</code><small>{c.explanation}</small></div>)}</div>
        </div>}
        {proposedActions.length > 0 && <div className="analyst-cards-block">
          <b><SearchCheck size={13}/> Suggested authorized pivots</b>
          <div className="pivot-chips">{proposedActions.map((act: any, i: number) => <button key={i} className="pivot-btn" title={act.reason} onClick={() => navigate(`/investigations?new=1&targetType=${encodeURIComponent(act.target_type)}&target=${encodeURIComponent(act.target)}&title=${encodeURIComponent(`Pivot: ${act.target}`)}`)}><SearchCheck size={12}/> [{act.target_type}] {act.target}</button>)}</div>
        </div>}
        {crossMatches.length > 0 && <div className="corr-list">{crossMatches.map((m: any, i: number) => <Link key={i} to={`/investigations/${m.investigation_id}`} className="corr-item"><code>{m.entity_type}: {m.value}</code><small>{m.reason} → {m.investigation_title}</small></Link>)}</div>}
        {answer.evidence_refs?.length > 0 && <div className="answer-citations">Evidence references: {answer.evidence_refs.join(', ')}</div>}
      </Card>}

      {ask.error && <div className="error-message">{ask.error.message}</div>}
      <form className="analyst-input-card" onSubmit={submit}><textarea value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="Ask a question about this investigation..." rows={3}/><div><span><FileSearch size={14}/> Grounded in collected evidence, contradictions & cross-workspace correlation</span><Button type="submit" disabled={!id || !question.trim() || ask.isPending}>{ask.isPending ? 'Analyzing...' : 'Ask analyst'}<ArrowUp size={15}/></Button></div></form>
    </div>
  </div>
}
