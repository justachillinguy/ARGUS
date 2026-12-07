import { FormEvent, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Bot, Check, ChevronDown, ChevronRight, Copy, Cpu, Hand, Play, Send, Sparkles, Terminal, UserCheck, X,
} from 'lucide-react'
import { AIInteractionMode, AIModeWorkspace, AITaskPromptItem, api } from '../lib/api'
import { buildFullAISetupPrompt, MCP_CLIENT_CONFIG_SNIPPET } from '../lib/aiOnboardingPrompt'
import { Card } from './ui/Card'
import { Badge } from './ui/Badge'
import { Button } from './ui/Button'
import { Input } from './ui/Input'

const MODE_META: Record<AIInteractionMode, { label: string; desc: string; badgeClass: string }> = {
  manual: {
    label: 'Manual',
    desc: 'Pure human analyst control. Automated LLM endpoints are disabled; you run collectors, inspect evidence, and make decisions directly.',
    badgeClass: 'status-muted',
  },
  hybrid: {
    label: 'Hybrid (Human + AI Endpoint)',
    desc: 'Mixes human review with AI. Can invoke a configured LLM endpoint AND build task-specific prompts with human approval for proposed actions.',
    badgeClass: 'status-pending',
  },
  ai_only: {
    label: 'Full AI (Agent Prompts · No Endpoint)',
    desc: 'Pure AI agent mode. Builds task-specific prompts for external/local AI agents via CLI (`argus ai`) or MCP (`argus mcp`) — never calls an LLM HTTP endpoint directly.',
    badgeClass: 'status-completed',
  },
}

export function AIModePanel({
  investigationId,
  initialTargetApp = '',
  target = '',
  targetType = '',
}: {
  investigationId: number
  initialTargetApp?: string
  target?: string
  targetType?: string
}) {
  const queryClient = useQueryClient()
  const [customGoal, setCustomGoal] = useState('')
  const [targetApp, setTargetApp] = useState(initialTargetApp)
  const [expandedPromptId, setExpandedPromptId] = useState<number | null>(null)
  const [agentTextById, setAgentTextById] = useState<Record<number, string>>({})
  const [agentName, setAgentName] = useState('argus-agent')
  const [autoApply, setAutoApply] = useState(true)
  const [copiedId, setCopiedId] = useState<string>('')
  const [actionMsg, setActionMsg] = useState('')

  const { data: ws } = useQuery({
    queryKey: ['ai-mode', investigationId],
    queryFn: () => api<AIModeWorkspace>(`/api/v1/investigations/${investigationId}/ai-mode`),
    enabled: !!investigationId,
  })

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['ai-mode', investigationId] })
    queryClient.invalidateQueries({ queryKey: ['investigation', investigationId] })
  }

  const setMode = useMutation({
    mutationFn: (ai_mode: AIInteractionMode) =>
      api(`/api/v1/investigations/${investigationId}/ai-mode`, { method: 'PATCH', body: JSON.stringify({ ai_mode }) }),
    onSuccess: () => { setActionMsg(''); invalidate() },
  })

  const buildPrompts = useMutation({
    mutationFn: (payload: { task_goal?: string; target_app?: string }) =>
      api(`/api/v1/investigations/${investigationId}/ai-mode/prompts`, { method: 'POST', body: JSON.stringify(payload) }),
    onSuccess: (res: any) => {
      setCustomGoal('')
      if (res?.tasks?.[0]?.id) setExpandedPromptId(res.tasks[0].id)
      invalidate()
    },
  })

  const execTask = useMutation({
    mutationFn: ({ promptId, via, response_text }: { promptId: number; via: 'agent' | 'endpoint'; response_text?: string }) =>
      api(`/api/v1/investigations/${investigationId}/ai-mode/tasks/${promptId}/execute`, {
        method: 'POST',
        body: JSON.stringify({
          via,
          agent_name: agentName,
          response_text: response_text || '',
          auto_apply: activeMode === 'ai_only' ? autoApply : false,
        }),
      }),
    onSuccess: () => { setActionMsg('Task response recorded.'); invalidate() },
    onError: (err: Error) => setActionMsg(err.message),
  })

  const approveTask = useMutation({
    mutationFn: ({ promptId, decision }: { promptId: number; decision: 'approved' | 'rejected' }) =>
      api(`/api/v1/investigations/${investigationId}/ai-mode/tasks/${promptId}/approve`, {
        method: 'POST',
        body: JSON.stringify({ decision }),
      }),
    onSuccess: () => { setActionMsg('Decision applied to workspace.'); invalidate() },
  })

  const activeMode: AIInteractionMode = ws?.ai_mode || 'hybrid'
  const tasks: AITaskPromptItem[] = ws?.tasks || []

  const copyText = (key: string, text: string) => {
    const shouldPrefix = key !== 'inv-id' && key !== 'mcp-json'
      && !text.includes(`Investigation ID: ${investigationId}`)
      && !text.includes(`Investigation: #${investigationId}`)
    const payload = shouldPrefix
      ? `ARGUS Investigation ID: #${investigationId}${target ? ` (${target})` : ''}\n${text}`
      : text
    navigator.clipboard?.writeText(payload)
    setCopiedId(key)
    setTimeout(() => setCopiedId(''), 1800)
  }

  const handleBuildCustom = (e: FormEvent) => {
    e.preventDefault()
    buildPrompts.mutate({ task_goal: customGoal.trim(), target_app: targetApp.trim() })
  }

  return (
    <Card className="evidence-card ai-mode-card">
      <div className="card-heading">
        <div>
          <h2><Bot size={16}/> ARGUS AI Mode &amp; Agent Task Orchestrator</h2>
          <p>{MODE_META[activeMode].desc}</p>
        </div>
        <div className="ai-mode-pills" role="group" aria-label="ARGUS AI Mode">
          <button
            type="button"
            className={activeMode === 'manual' ? 'active' : ''}
            onClick={() => setMode.mutate('manual')}
            disabled={setMode.isPending}
          >
            <Hand size={12}/> Manual
          </button>
          <button
            type="button"
            className={activeMode === 'hybrid' ? 'active' : ''}
            onClick={() => setMode.mutate('hybrid')}
            disabled={setMode.isPending}
          >
            <UserCheck size={12}/> Hybrid
          </button>
          <button
            type="button"
            className={activeMode === 'ai_only' ? 'active' : ''}
            onClick={() => setMode.mutate('ai_only')}
            disabled={setMode.isPending}
          >
            <Cpu size={12}/> Full AI (Agent)
          </button>
        </div>
      </div>

      <div className="ai-mode-status-row">
        <button
          type="button"
          className="pivot-btn active"
          onClick={() => copyText('inv-id', String(investigationId))}
        >
          <Copy size={11}/> {copiedId === 'inv-id' ? `Copied ID #${investigationId}!` : `Investigation ID: #${investigationId}`}
        </button>
        <Badge className={MODE_META[activeMode].badgeClass}>{MODE_META[activeMode].label}</Badge>
        <Badge className={ws?.endpoint_allowed && ws?.endpoint_configured ? 'status-completed' : 'status-muted'}>
          {activeMode === 'ai_only'
            ? 'Endpoint blocked in Full AI (uses Agent CLI/MCP)'
            : activeMode === 'manual'
              ? 'Endpoint disabled in Manual mode'
              : ws?.endpoint_configured
                ? 'LLM Endpoint ready (Hybrid)'
                : 'No LLM Endpoint in backend/.env (Agent prompt mode active)'}
        </Badge>
        <code className="mono ai-cli-chip"><Terminal size={11}/> {ws?.cli_hint || `argus ai build-prompts ${investigationId}`}</code>
        <code className="mono ai-cli-chip">MCP: {ws?.mcp_command || 'argus mcp'}</code>
      </div>

      {activeMode === 'ai_only' && (() => {
        const setupPrompt = buildFullAISetupPrompt({ investigationId, target, targetType })
        return (
          <div className="ai-setup-card">
            <div className="ai-setup-card-head">
              <b><Bot size={13}/> Full AI Agent Setup Prompt &amp; Anti-Drift Playbook (Investigation #{investigationId})</b>
              <div className="row-actions">
                <button
                  type="button"
                  className="pivot-btn active"
                  onClick={() => copyText('setup-master', setupPrompt)}
                >
                  <Copy size={11}/> {copiedId === 'setup-master' ? 'Copied Setup Prompt!' : 'Copy Master Setup Prompt'}
                </button>
                <button
                  type="button"
                  className="pivot-btn"
                  onClick={() => copyText('mcp-json', MCP_CLIENT_CONFIG_SNIPPET)}
                >
                  <Terminal size={11}/> {copiedId === 'mcp-json' ? 'Copied MCP JSON!' : 'Copy MCP Config'}
                </button>
              </div>
            </div>
            <small className="muted">
              Give the Master Setup Prompt to any external/local AI agent so it follows the strict MCP/CLI loop, cites Evidence IDs (E#), checks contradictions, and never fabricates data or gets lost.
            </small>
            <pre className="ai-setup-pre">{setupPrompt}</pre>
          </div>
        )
      })()}

      <form className="ai-prompt-builder" onSubmit={handleBuildCustom}>
        <Input
          value={targetApp}
          onChange={(e) => setTargetApp(e.target.value)}
          placeholder="Optional target app (e.g. Google Play Games, GitHub, Steam, Discord)..."
          style={{ maxWidth: '280px' }}
        />
        <Input
          value={customGoal}
          onChange={(e) => setCustomGoal(e.target.value)}
          placeholder="Custom task goal for AI agent (leave blank to compile all task-specific prompts)..."
        />
        <Button type="submit" size="sm" disabled={buildPrompts.isPending}>
          <Sparkles size={13}/> {buildPrompts.isPending ? 'Building...' : customGoal.trim() || targetApp.trim() ? 'Build task prompt' : 'Build all task prompts'}
        </Button>
      </form>

      {actionMsg && <div className="description-banner">{actionMsg}</div>}

      {tasks.length > 0 ? (
        <div className="ai-task-list">
          {tasks.map((task) => {
            const isOpen = expandedPromptId === task.id
            const draft = agentTextById[task.id] ?? ''
            return (
              <div key={task.id} className="intel-panel-card">
                <div className="card-heading" style={{ marginBottom: '4px' }}>
                  <div style={{ cursor: 'pointer' }} onClick={() => setExpandedPromptId(isOpen ? null : task.id)}>
                    <div className="row-actions">
                      {isOpen ? <ChevronDown size={14}/> : <ChevronRight size={14}/>}
                      <b>{task.title}</b>
                      <Badge>{task.category}</Badge>
                      {task.target_app && <Badge className="status-pending">{task.target_app}</Badge>}
                    </div>
                    <small className="muted">Task #{task.id} · Key: {task.task_key} · Mode: {task.execution_mode}{task.executed_by ? ` · By ${task.executed_by}` : ''}</small>
                  </div>
                  <div className="row-actions">
                    <Badge className={task.status === 'completed' ? 'status-completed' : task.status === 'awaiting_human' ? 'status-warning' : task.status === 'rejected' ? 'status-failed' : 'status-pending'}>
                      {task.status.replace('_', ' ')}
                    </Badge>
                    <button
                      type="button"
                      className="pivot-btn"
                      onClick={() => copyText(`p-${task.id}`, task.prompt_text)}
                    >
                      <Copy size={11}/> {copiedId === `p-${task.id}` ? `Copied (#${investigationId})!` : 'Copy prompt'}
                    </button>
                    <button
                      type="button"
                      className="pivot-btn"
                      onClick={() => copyText(`cli-${task.id}`, `argus ai prompt ${investigationId} ${task.id}`)}
                    >
                      <Terminal size={11}/> {copiedId === `cli-${task.id}` ? 'Copied!' : 'Copy CLI'}
                    </button>
                    {activeMode === 'hybrid' && (
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={!ws?.endpoint_configured || execTask.isPending}
                        title={ws?.endpoint_configured ? 'Run this task prompt using the configured LLM endpoint' : 'Configure an LLM endpoint in backend/.env first'}
                        onClick={() => execTask.mutate({ promptId: task.id, via: 'endpoint' })}
                      >
                        <Play size={11}/> Run endpoint
                      </Button>
                    )}
                  </div>
                </div>

                {isOpen && (
                  <div className="ai-task-body">
                    <pre className="task-prompt-pre">{task.prompt_text}</pre>

                    {task.response_text && (
                      <div className="inline-ai-reply">
                        <div className="answer-heading">
                          <span><Sparkles size={12}/> AGENT / ANALYST RESPONSE</span>
                          <small>{task.executed_by}</small>
                        </div>
                        <pre>{task.response_text}</pre>
                      </div>
                    )}

                    {task.proposed_actions?.length > 0 && (
                      <div className="drilldown-block">
                        <b>Proposed actions ({task.proposed_actions.length})</b>
                        <div className="pivot-chips">
                          {task.proposed_actions.map((act, idx) => (
                            <Badge key={idx}>{String(act.action)}: {String(act.module_id || act.target || act.title || act.note || '')}</Badge>
                          ))}
                        </div>
                        {task.status === 'awaiting_human' && activeMode !== 'ai_only' && (
                          <div className="row-actions" style={{ marginTop: '6px' }}>
                            <Button size="sm" onClick={() => approveTask.mutate({ promptId: task.id, decision: 'approved' })} disabled={approveTask.isPending}>
                              <Check size={12}/> Approve &amp; apply actions
                            </Button>
                            <Button size="sm" variant="danger" onClick={() => approveTask.mutate({ promptId: task.id, decision: 'rejected' })} disabled={approveTask.isPending}>
                              <X size={12}/> Reject
                            </Button>
                          </div>
                        )}
                      </div>
                    )}

                    <div className="play-import-box">
                      <div className="row-actions">
                        <Input value={agentName} onChange={(e) => setAgentName(e.target.value)} placeholder="Agent name" style={{ maxWidth: '180px', height: '32px' }}/>
                        {activeMode === 'ai_only' && (
                          <label className="consent-line" style={{ fontSize: '11px' }}>
                            <input type="checkbox" checked={autoApply} onChange={(e) => setAutoApply(e.target.checked)}/>
                            <span>Auto-apply safe agent actions (Full AI mode)</span>
                          </label>
                        )}
                      </div>
                      <textarea
                        className="input textarea"
                        rows={3}
                        value={draft}
                        onChange={(e) => setAgentTextById((prev) => ({ ...prev, [task.id]: e.target.value }))}
                        placeholder="Paste AI agent output (or JSON proposed_actions block) to apply to this task..."
                      />
                      <div className="row-actions">
                        <Button
                          size="sm"
                          disabled={!draft.trim() || execTask.isPending}
                          onClick={() => execTask.mutate({ promptId: task.id, via: 'agent', response_text: draft })}
                        >
                          <Send size={12}/> Submit agent response
                        </Button>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            )
          })}
        </div>
      ) : (
        <div className="empty-inline">
          Click <b>Build all task prompts</b> or specify a target app (e.g. Google Play Games, GitHub) to compile task-specific agent prompts.
        </div>
      )}
    </Card>
  )
}
