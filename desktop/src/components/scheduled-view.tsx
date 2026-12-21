import { useCallback, useEffect, useMemo, useState } from "react"
import { CalendarDays, Check, ChevronLeft, ChevronRight, Clock, LoaderCircle, Pause, Play, RefreshCw, RotateCcw, Settings } from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Switch } from "@/components/ui/switch"
import { api } from "@/lib/api"
import { translate, type TranslationMap } from "@/lib/i18n"
import type { ScheduleCard, SchedulePayload, ScriptMenu } from "@/types"

interface ScheduledViewProps {
  instance: string
  menu: ScriptMenu
  translations: TranslationMap
  state: number
  onStart?: () => Promise<void>
  onStop?: () => Promise<void>
  onChanged?: () => void
}

const WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
const CARD_ICONS: Record<string, string> = {
  demon: "👹",
  duel: "⚔️",
  twilight: "🌙",
  chess: "♟️",
  coop: "🤝",
  hyakki: "👻",
  area: "🗡️",
  hunt: "🐉",
  gate: "⛩️",
  banquet: "🍱",
  abyss: "🌑",
  dokan: "🏯",
  retreat: "👺",
  custom: "📅",
}

const CATEGORIES: Array<{ key: string; label: string }> = [
  { key: "all", label: "全部" },
  { key: "daily", label: "日常" },
  { key: "weekly", label: "周常" },
  { key: "guild", label: "寮活动" },
]

/** 日程：游戏固定日程卡片 + 日历视图 + 今日日程。 */
export function ScheduledView({ instance, translations, state, onStart, onStop, onChanged }: ScheduledViewProps) {
  const [data, setData] = useState<SchedulePayload>()
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState<string>()
  const [error, setError] = useState<string>()
  const [cursor, setCursor] = useState(() => startOfMonth(new Date()))
  const [selected, setSelected] = useState<ScheduleCard>()
  const [category, setCategory] = useState("all")

  const load = useCallback(async (initial = false) => {
    if (!instance) return
    if (initial) setLoading(true)
    try {
      setData(await api.schedule(instance))
      setError(undefined)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason))
    } finally {
      if (initial) setLoading(false)
    }
  }, [instance])

  useEffect(() => {
    setData(undefined)
    setSelected(undefined)
    void load(true)
    const timer = window.setInterval(() => void load(), 15000)
    return () => window.clearInterval(timer)
  }, [load])

  const cards = data?.schedules ?? []
  const summary = data?.summary ?? {}

  const saveCards = async (next: ScheduleCard[]) => {
    setBusy("save")
    setError(undefined)
    try {
      await api.setScheduleCards(instance, next)
      setData((current) => current ? { ...current, schedules: next } : current)
      onChanged?.()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason))
      throw reason
    } finally {
      setBusy(undefined)
    }
  }

  const toggleCard = async (card: ScheduleCard) => {
    if (busy) return
    setBusy(`card:${card.id}`)
    try {
      await saveCards(cards.map((item) => item.id === card.id ? { ...item, enable: !item.enable } : item))
      await load()
    } catch { /* 错误已在 saveCards 中显示 */ } finally {
      setBusy(undefined)
    }
  }

  const enableAll = async () => {
    if (busy || !cards.length) return
    setBusy("all")
    try {
      await saveCards(cards.map((item) => ({ ...item, enable: true })))
      await load()
    } catch { /* ignore */ } finally {
      setBusy(undefined)
    }
  }

  const controlInstance = async () => {
    const stop = state === 1
    if (stop ? !onStop : !onStart) return
    setBusy("control")
    try {
      await (stop ? onStop!() : onStart!())
      onChanged?.()
      await load()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason))
    } finally {
      setBusy(undefined)
    }
  }

  const showCard = (card: ScheduleCard) => setSelected(card)

  const days = useMemo(() => monthGrid(cursor), [cursor])
  const today = isoDate(new Date())
  const todayItems = useMemo(
    () => cards.filter((card) => card.enable && occursOn(card, new Date())).sort(compareCards),
    [cards],
  )
  const activeCount = cards.filter((card) => isCardActive(card, new Date())).length
  const enabledCount = cards.filter((card) => card.enable).length

  const filterCards = (key: string) => key === "all" ? cards : cards.filter((card) => card.category === key)
  const visibleCards = filterCards(category)

  const monthCounts = useMemo(() => {
    const map = new Map<string, ScheduleCard[]>()
    for (const card of cards) {
      if (!card.enable) continue
      for (const { date } of days) {
        if (!occursOn(card, date)) continue
        const key = isoDate(date)
        const list = map.get(key) ?? []
        list.push(card)
        map.set(key, list)
      }
    }
    for (const list of map.values()) list.sort(compareCards)
    return map
  }, [cards, days])

  return <div className="space-y-5">
    <section className="subtle-grid relative overflow-hidden rounded-2xl border bg-card p-7">
      <div className="absolute -right-20 -top-24 h-72 w-72 rounded-full bg-primary/10 blur-3xl" />
      <div className="relative flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="mb-3 flex items-center gap-2"><Badge variant="outline">日程</Badge><span className="text-xs text-muted-foreground">SCHEDULE · 游戏日程</span></div>
          <h2 className="text-2xl font-semibold tracking-tight">日程</h2>
          <p className="mt-2 text-sm text-muted-foreground">只需开启需要的游戏日程；日历会展示全部已启用日程，队伍成员也会同步当前日程状态。</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="flex items-center gap-2 rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-1.5 text-xs text-amber-300">
            <span className="h-1.5 w-1.5 rounded-full bg-amber-400" />
            {activeCount ? `${activeCount} 个日程进行中` : `已启用 ${enabledCount} 项日程`}
          </span>
          <Button variant="outline" size="sm" onClick={() => setCursor(startOfMonth(new Date()))}><RefreshCw />回到今天</Button>
          {(onStart || onStop) && <Button size="sm" variant={state === 1 ? "outline" : "default"} disabled={busy === "control"} onClick={() => void controlInstance()}>
            {busy === "control" ? <LoaderCircle className="animate-spin" /> : state === 1 ? <Pause /> : <Play />}
            {state === 1 ? "暂停调度" : "全部启动"}
          </Button>}
          <Button size="sm" variant="outline" onClick={() => void enableAll()} disabled={!cards.length || !!busy}>{busy === "all" ? <LoaderCircle className="animate-spin" /> : <Check />}全部启用</Button>
        </div>
      </div>
    </section>

    {error && <div className="rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-3 text-sm text-destructive">{error}</div>}

    <Card className="glass">
      <CardHeader className="pb-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle className="flex items-center gap-2 text-base"><CalendarDays className="h-4 w-4 text-primary" />游戏日程</CardTitle>
          <div className="flex flex-wrap items-center gap-1 rounded-lg border bg-background/40 p-1">
            {CATEGORIES.map((item) => {
              const count = item.key === "all" ? cards.length : cards.filter((card) => card.category === item.key).length
              if (!count) return null
              return <button
                key={item.key}
                type="button"
                onClick={() => setCategory(item.key)}
                className={`rounded-md px-2.5 py-1 text-[11px] transition ${category === item.key ? "bg-primary text-primary-foreground shadow-sm" : "text-muted-foreground hover:text-foreground"}`}
              >
                {item.label} <span className="opacity-70">{count}</span>
              </button>
            })}
          </div>
        </div>
      </CardHeader>
      <CardContent>
        {loading && !cards.length && <p className="flex items-center justify-center gap-2 py-10 text-xs text-muted-foreground"><LoaderCircle className="h-3.5 w-3.5 animate-spin" />正在读取日程</p>}
        {!loading && !cards.length && <p className="rounded-lg border border-dashed px-3 py-10 text-center text-xs text-muted-foreground">暂无日程配置</p>}
        <div className="grid gap-3 md:grid-cols-2">
          {visibleCards.map((card) => <ScheduleCardView
            key={card.id}
            card={card}
            busy={busy === `card:${card.id}` || busy === "save"}
            onToggle={() => void toggleCard(card)}
            onDetail={() => showCard(card)}
          />)}
        </div>
      </CardContent>
    </Card>

    <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_360px]">
      <Card className="glass">
        <CardHeader className="pb-3">
          <CardTitle className="flex items-center justify-between text-base">
            <span className="flex items-center gap-2"><CalendarDays className="h-4 w-4 text-primary" />{cursor.getFullYear()} 年 {cursor.getMonth() + 1} 月</span>
            <span className="flex items-center gap-1">
              <Button variant="ghost" size="icon" className="h-7 w-7" onClick={() => setCursor(addMonths(cursor, -1))}><ChevronLeft /></Button>
              <Button variant="ghost" size="sm" onClick={() => setCursor(startOfMonth(new Date()))}>今天</Button>
              <Button variant="ghost" size="icon" className="h-7 w-7" onClick={() => setCursor(addMonths(cursor, 1))}><ChevronRight /></Button>
            </span>
          </CardTitle>
        </CardHeader>
        <CardContent>
          <div className="grid grid-cols-7 gap-1 text-center text-[11px] text-muted-foreground">
            {WEEKDAYS.map((day) => <div key={day} className="py-1">{day}</div>)}
          </div>
          <div className="mt-1 grid grid-cols-7 gap-1">
            {days.map(({ date, current }) => {
              const key = isoDate(date)
              const items = monthCounts.get(key) ?? []
              const isToday = key === today
              return <div key={key} className={`min-h-[96px] rounded-lg border p-1.5 ${current ? "bg-background/50" : "bg-background/20 opacity-45"}`}>
                <div className="flex items-center justify-between">
                  <span className={`inline-flex h-5 min-w-5 items-center justify-center rounded-full px-1 text-[10px] ${isToday ? "bg-primary text-primary-foreground" : "text-muted-foreground"}`}>{date.getDate()}</span>
                  {items.length > 2 && <span className="text-[9px] text-muted-foreground">+{items.length - 2}</span>}
                </div>
                <div className="mt-1 space-y-0.5">
                  {items.slice(0, 2).map((item) => <button
                    key={item.id}
                    type="button"
                    onClick={() => showCard(item)}
                    className="flex w-full items-center gap-1 truncate rounded px-1 py-0.5 text-left text-[10px] hover:bg-secondary"
                    title={`${formatCardTime(item)} ${item.name}`}
                  >
                    <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${item.category === "guild" ? "bg-sky-400" : "bg-primary"}`} />
                    <span className="font-mono text-[9px] text-muted-foreground">{item.all_day ? "全天" : item.start}</span>
                    <span className="truncate">{item.name}</span>
                  </button>)}
                </div>
              </div>
            })}
          </div>
        </CardContent>
      </Card>

      <Card className="glass">
        <CardHeader className="pb-3">
          <CardTitle className="flex items-center justify-between text-base">
            <span className="flex items-center gap-2"><Clock className="h-4 w-4 text-primary" />今日日程</span>
            <span className="text-[11px] font-normal text-muted-foreground">{todayItems.length} 项</span>
          </CardTitle>
        </CardHeader>
        <CardContent className="max-h-[520px] space-y-1.5 overflow-y-auto">
          {!todayItems.length && <p className="rounded-lg border border-dashed px-3 py-8 text-center text-xs text-muted-foreground">今天没有已启用的日程</p>}
          {todayItems.map((card) => {
            const active = isCardActive(card, new Date())
            return <button key={card.id} type="button" onClick={() => showCard(card)} className="flex w-full items-center gap-2 rounded-lg border bg-background/40 px-2.5 py-2 text-left hover:bg-secondary/40">
              <span className="text-base">{CARD_ICONS[card.icon ?? "custom"] ?? "📅"}</span>
              <div className="min-w-0 flex-1">
                <p className="truncate text-xs font-medium">{card.name}</p>
                <p className="text-[10px] text-muted-foreground">{formatCardTime(card)} · {formatDays(card.days)} · {formatQuota(card)}</p>
              </div>
              <Badge variant={active ? "success" : "outline"} className="shrink-0 text-[9px]">{active ? "进行中" : "待开始"}</Badge>
            </button>
          })}
          {!!enabledCount && <p className="pt-2 text-center text-[10px] text-muted-foreground">共启用 {enabledCount} 项日程</p>}
        </CardContent>
      </Card>
    </div>

    <ScheduleCardDialog
      instance={instance}
      card={selected}
      translations={translations}
      summary={summary}
      onClose={() => setSelected(undefined)}
      onSave={async (next) => {
        await saveCards(cards.map((item) => item.id === next.id ? next : item))
        setSelected(undefined)
        await load()
      }}
      onRun={async () => {
        if (!selected?.task) return
        await api.runTask(instance, selected.task)
        onChanged?.()
      }}
    />
  </div>
}

function ScheduleCardView({ card, busy, onToggle, onDetail }: {
  card: ScheduleCard
  busy: boolean
  onToggle: () => void
  onDetail: () => void
}) {
  const warm = card.category !== "guild"
  return <div className={`relative overflow-hidden rounded-xl border p-3.5 transition ${card.enable
    ? warm
      ? "border-amber-400/50 bg-gradient-to-r from-amber-500/15 via-rose-500/10 to-transparent shadow-[0_0_0_1px_rgba(251,191,36,0.08)]"
      : "border-sky-400/50 bg-gradient-to-r from-sky-500/15 via-indigo-500/10 to-transparent"
    : "border-border/70 bg-background/40 hover:border-border"}`}>
    <div className="flex items-center gap-3">
      <div className={`flex h-14 w-14 shrink-0 items-center justify-center rounded-full border-2 text-2xl shadow-inner ${warm ? "border-amber-300/50 bg-gradient-to-br from-amber-200/80 to-rose-300/70" : "border-sky-300/50 bg-gradient-to-br from-sky-200/80 to-indigo-300/70"}`}>
        {CARD_ICONS[card.icon ?? "custom"] ?? "📅"}
      </div>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="truncate text-base font-semibold tracking-tight">{card.name}</span>
          {card.category === "guild" && <Badge variant="secondary" className="h-4 px-1.5 text-[9px]">寮</Badge>}
          {!card.supported && <Badge variant="outline" className="h-4 px-1.5 text-[9px]">仅提醒</Badge>}
          {card.custom && <Badge variant="outline" className="h-4 px-1.5 text-[9px]">可自定</Badge>}
        </div>
        <p className="mt-1 font-mono text-xs text-muted-foreground">{formatCardTime(card)} · <span className="font-sans text-[11px] text-foreground/80">{formatQuota(card)}</span></p>
        <p className="mt-0.5 truncate text-[11px] text-muted-foreground">{formatDays(card.days)} · {card.description}</p>
      </div>
      <div className="flex shrink-0 flex-col items-end gap-1.5 sm:flex-row sm:items-center">
        <Button
          size="sm"
          variant={card.enable ? "default" : "outline"}
          disabled={busy}
          onClick={onToggle}
          className={card.enable ? "min-w-[64px] bg-gradient-to-b from-amber-400 to-amber-600 text-stone-950 hover:from-amber-300 hover:to-amber-500" : "min-w-[64px]"}
        >
          {busy ? <LoaderCircle className="animate-spin" /> : card.enable ? <Check /> : null}
          {card.enable ? "已启用" : "启用"}
        </Button>
        <Button size="sm" variant="ghost" onClick={onDetail} title="详细设置" className="h-8 px-2 text-xs">
          <Settings className="h-3.5 w-3.5" />设置
        </Button>
      </div>
    </div>
  </div>
}

function ScheduleCardDialog({ instance, card, translations, summary, onClose, onSave, onRun }: {
  instance: string
  card?: ScheduleCard
  translations: TranslationMap
  summary: SchedulePayload["summary"]
  onClose: () => void
  onSave: (card: ScheduleCard) => Promise<void>
  onRun: () => Promise<void>
}) {
  const [draft, setDraft] = useState<ScheduleCard>()
  const [busy, setBusy] = useState<string>()

  useEffect(() => { setDraft(card ? { ...card, days: [...card.days] } : undefined) }, [card])

  if (!draft) return null
  const taskName = draft.task ? translate(draft.task, translations) : ""
  const status = draft.task ? summary[draft.task] : undefined

  const act = async (key: string, action: () => Promise<void>) => {
    setBusy(key)
    try { await action() } catch { /* 错误由上层显示 */ } finally { setBusy(undefined) }
  }

  const toggleDay = (day: number) => {
    const days = draft.days.includes(day) ? draft.days.filter((item) => item !== day) : [...draft.days, day].sort((a, b) => a - b)
    setDraft({ ...draft, days })
  }

  const resetTimes = () => {
    const quota = defaultQuota(draft.id)
    if (draft.id === "demon_encounter") setDraft({ ...draft, start: "17:00", end: "23:00", all_day: false, days: [], ...quota })
    else if (draft.id === "duel") setDraft({ ...draft, start: "12:00", end: "23:00", all_day: false, days: [], ...quota })
    else if (draft.id === "other_world_twilight" || draft.id === "baigui_chess") setDraft({ ...draft, all_day: true, days: [], ...quota })
    else if (draft.id === "coop_duel" || draft.id === "hyakki_duel") setDraft({ ...draft, start: "10:00", end: "23:00", all_day: false, days: [], ...quota })
    else if (draft.id === "area_boss") setDraft({ ...draft, start: "06:00", end: "23:59", all_day: false, days: [], ...quota })
    else if (draft.id === "hunt") setDraft({ ...draft, start: "06:00", end: "23:00", all_day: false, days: [1, 2, 3, 4], ...quota })
    else if (draft.id === "hunt_gate") setDraft({ ...draft, start: "17:00", end: "23:00", all_day: false, days: [5, 6, 7], ...quota })
    else if (draft.id === "abyss_shadows") setDraft({ ...draft, all_day: true, days: [5, 6, 7], ...quota })
    else if (draft.id === "demon_retreat") setDraft({ ...draft, all_day: true, days: [6], ...quota })
    else setDraft({ ...draft, all_day: true, days: [], ...quota })
  }

  return <Dialog open onOpenChange={(open) => { if (!open) onClose() }}>
    <DialogContent className="max-w-lg">
      <DialogHeader>
        <div className="flex items-center gap-2 text-[10px] uppercase tracking-[0.16em] text-muted-foreground">
          <span>日程设置 · {instance}</span>
          <Badge variant={draft.enable ? "success" : "secondary"} className="text-[9px]">{draft.enable ? "启用中" : "已关闭"}</Badge>
        </div>
        <DialogTitle className="flex items-center gap-2 text-xl">
          <span>{CARD_ICONS[draft.icon ?? "custom"] ?? "📅"}</span>{draft.name}
        </DialogTitle>
      </DialogHeader>

      <div className="space-y-4">
        <p className="rounded-lg border bg-background/40 px-3 py-2 text-xs text-muted-foreground">
          {draft.description}
          {!draft.supported && <span className="mt-1 block text-amber-400">该日程暂无自动任务，仅用于日历展示和日程状态提醒。</span>}
        </p>

        <div className="space-y-2">
          <Row label="启用日程" value={draft.enable ? "已启用" : "未启用"} />
          <div className="flex items-center justify-between gap-3 border-b border-border/60 pb-2">
            <span className="text-xs text-muted-foreground">状态</span>
            <Switch checked={draft.enable} onCheckedChange={(value) => setDraft({ ...draft, enable: value })} />
          </div>
          <Row label="关联任务" value={draft.supported ? taskName || draft.task : "仅提醒（暂无自动任务）"} />
          {status && <Row label="最近计划" value={status.next_run && !status.next_run.startsWith("2023-01-01") ? status.next_run : "按日程窗口执行"} />}
        </div>

        <div className="rounded-lg border bg-background/40 p-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium">时间设置</span>
            <label className="flex items-center gap-2 text-[11px] text-muted-foreground">
              <Switch checked={draft.all_day} onCheckedChange={(value) => setDraft({ ...draft, all_day: value })} />全天开放
            </label>
          </div>
          {!draft.all_day && <div className="mt-2 flex items-center gap-2">
            <Input type="time" value={draft.start} onChange={(event) => setDraft({ ...draft, start: event.target.value })} />
            <span className="text-muted-foreground">-</span>
            <Input type="time" value={draft.end} onChange={(event) => setDraft({ ...draft, end: event.target.value })} />
          </div>}
          {draft.all_day && <p className="mt-2 text-[11px] text-muted-foreground">全天开放，只按下面的星期范围生效。</p>}

          <div className="mt-3">
            <div className="flex items-center justify-between text-[11px] text-muted-foreground">
              <span>生效星期（不选＝每天）</span>
              <button type="button" onClick={() => setDraft({ ...draft, days: [] })} className="hover:text-foreground">清空=每天</button>
            </div>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {WEEKDAYS.map((label, index) => {
                const day = index + 1
                const active = draft.days.includes(day)
                return <button
                  key={day}
                  type="button"
                  onClick={() => toggleDay(day)}
                  className={`rounded-md border px-2 py-1 text-[11px] ${active ? "border-primary bg-primary/15 text-primary" : "text-muted-foreground hover:border-border"}`}
                >{label}</button>
              })}
            </div>
          </div>
        </div>

        <div className="rounded-lg border bg-background/40 p-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium">完成次数</span>
            <span className="text-[11px] text-muted-foreground">{draft.supported ? `${draft.period === "weekly" ? "每周" : "每天"}重置` : "仅提醒日程"}</span>
          </div>
          {draft.supported ? <div className="mt-2 flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-1 rounded-md border bg-background/60 p-0.5">
              {(["daily", "weekly"] as const).map((value) => <button
                key={value}
                type="button"
                onClick={() => setDraft({ ...draft, period: value })}
                className={`rounded px-2 py-1 text-[11px] ${draft.period === value ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground"}`}
              >{value === "daily" ? "每日" : "每周"}</button>)}
            </div>
            <div className="flex items-center gap-1.5">
              <Input type="number" min={0} max={999} className="h-8 w-20" value={draft.count} onChange={(event) => setDraft({ ...draft, count: Math.max(0, Number(event.target.value) || 0) })} />
              <span className="text-[11px] text-muted-foreground">次/{draft.period === "weekly" ? "周" : "天"}</span>
            </div>
            {draft.count > 0 && draft.used !== undefined && <span className="text-[11px] text-muted-foreground">本周期已完成 {draft.used} / {draft.count}</span>}
          </div> : <p className="mt-2 text-[11px] text-muted-foreground">该日程暂未接入自动任务，不会统计次数。</p>}
          {draft.supported && <p className="mt-1.5 text-[10px] text-muted-foreground">0 表示不限次数；达到次数后本周期不再自动执行。</p>}
        </div>

        <div className="space-y-2">
          <div className="flex items-center justify-between gap-3 border-b border-border/60 pb-2">
            <span className="text-xs text-muted-foreground">抢占提前量</span>
            <div className="flex items-center gap-1.5">
              <Input type="number" min={0} max={60} className="h-8 w-20" value={draft.lead_minutes} onChange={(event) => setDraft({ ...draft, lead_minutes: Number(event.target.value) })} />
              <span className="text-[11px] text-muted-foreground">分钟</span>
            </div>
          </div>
          <div className="flex items-center justify-between gap-3 border-b border-border/60 pb-2">
            <span className="text-xs text-muted-foreground">备注</span>
            <Input className="h-8 max-w-[260px]" value={draft.note} onChange={(event) => setDraft({ ...draft, note: event.target.value })} placeholder="可选备注" />
          </div>
        </div>
      </div>

      <DialogFooter className="flex-wrap items-center justify-between gap-2 sm:justify-between">
        <span className="flex items-center gap-2">
          <Button variant="ghost" size="sm" onClick={resetTimes} disabled={!!busy}><RotateCcw />恢复默认</Button>
          {draft.supported && <Button variant="ghost" size="sm" onClick={() => void act("run", onRun)} disabled={!!busy}><Play />{busy === "run" ? "已提交" : "立即执行"}</Button>}
        </span>
        <span className="flex items-center gap-2">
          <Button variant="outline" size="sm" onClick={onClose}>取消</Button>
          <Button size="sm" onClick={() => void act("save", () => onSave(draft))} disabled={!!busy}>
            {busy === "save" ? <LoaderCircle className="animate-spin" /> : <Check />}保存设置
          </Button>
        </span>
      </DialogFooter>
    </DialogContent>
  </Dialog>
}

function Row({ label, value }: { label: string; value: string }) {
  return <div className="flex items-center justify-between gap-3 border-b border-border/60 pb-2">
    <span className="text-xs text-muted-foreground">{label}</span>
    <span className="truncate text-xs">{value}</span>
  </div>
}

function formatCardTime(card: ScheduleCard) {
  if (card.all_day) return "全天开放"
  return `${card.start}-${card.end}`
}

function formatQuota(card: ScheduleCard) {
  if (!card.supported && card.count <= 0) return "仅提醒"
  if (card.count <= 0) return "不限次数"
  return `${card.period === "weekly" ? "每周" : "每天"} ${card.count} 次`
}

function defaultQuota(id: string): { period: "daily" | "weekly"; count: number } {
  const weekly = ["duel", "hunt", "hunt_gate", "guild_banquet", "abyss_shadows", "demon_retreat"].includes(id)
  if (["baigui_chess", "coop_duel", "hyakki_duel"].includes(id)) return { period: "daily", count: 0 }
  if (id === "demon_encounter") return { period: "daily", count: 2 }
  return { period: weekly ? "weekly" : "daily", count: 1 }
}

function formatDays(days: number[]) {
  if (!days.length || days.length >= 7) return "每天"
  const names = days.map((day) => WEEKDAYS[day - 1]).filter(Boolean)
  if (days.length === 4 && days.every((day, index) => day === index + 1)) return "周一至周四"
  if (days.length === 3 && days.every((day, index) => day === index + 5)) return "周五至周日"
  return names.join("、")
}

function occursOn(card: ScheduleCard, date: Date) {
  if (!card.enable) return false
  if (!card.days.length) return true
  const weekday = date.getDay() === 0 ? 7 : date.getDay()
  return card.days.includes(weekday)
}

function parseTime(value: string) {
  const [hour, minute] = value.split(":").map(Number)
  return hour * 60 + minute
}

function isCardActive(card: ScheduleCard, now: Date) {
  if (!occursOn(card, now)) return false
  if (card.all_day) return true
  const current = now.getHours() * 60 + now.getMinutes()
  const start = parseTime(card.start)
  const end = parseTime(card.end)
  if (end > start) return start <= current && current < end
  return current >= start || current < end
}

function compareCards(a: ScheduleCard, b: ScheduleCard) {
  if (a.all_day !== b.all_day) return a.all_day ? -1 : 1
  return a.start.localeCompare(b.start) || a.name.localeCompare(b.name)
}

function startOfMonth(date: Date) {
  return new Date(date.getFullYear(), date.getMonth(), 1)
}

function addMonths(date: Date, delta: number) {
  return new Date(date.getFullYear(), date.getMonth() + delta, 1)
}

function isoDate(date: Date) {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`
}

function monthGrid(cursor: Date) {
  const first = startOfMonth(cursor)
  const offset = (first.getDay() + 6) % 7
  const start = new Date(first.getFullYear(), first.getMonth(), 1 - offset)
  return Array.from({ length: 42 }, (_, index) => {
    const date = new Date(start.getFullYear(), start.getMonth(), start.getDate() + index)
    return { date, current: date.getMonth() === cursor.getMonth() }
  })
}
