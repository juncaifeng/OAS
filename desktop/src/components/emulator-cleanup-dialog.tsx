import { useEffect, useState } from "react"
import { LoaderCircle, PowerOff } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { api } from "@/lib/api"
import type { EmulatorCleanupResult } from "@/types"

interface EmulatorCleanupDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  onDone?: () => void
}

export function EmulatorCleanupDialog({ open, onOpenChange, onDone }: EmulatorCleanupDialogProps) {
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<EmulatorCleanupResult>()
  const [error, setError] = useState<string>()

  useEffect(() => {
    if (!open) {
      setBusy(false)
      setResult(undefined)
      setError(undefined)
    }
  }, [open])

  const run = async () => {
    setBusy(true)
    setError(undefined)
    setResult(undefined)
    try {
      const next = await api.stopAllEmulators()
      setResult(next)
      onDone?.()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason))
    } finally {
      setBusy(false)
    }
  }

  return <Dialog open={open} onOpenChange={(value) => { if (!busy) onOpenChange(value) }}>
    <DialogContent>
      <DialogHeader>
        <DialogTitle className="flex items-center gap-2"><PowerOff className="h-4 w-4" />关闭所有模拟器</DialogTitle>
        <DialogDescription>将先停止所有运行中的 OAS 实例，再强制结束 MuMu / Nemu / Nox / BlueStacks / LDPlayer 等模拟器进程及后台服务（如 MuMuRemoteService）。停止 Windows 服务时可能会弹出管理员授权（UAC）。</DialogDescription>
      </DialogHeader>
      <div className="space-y-3 py-2 text-sm">
        <p className="text-muted-foreground">用于模拟器卡死或退出后后台残留大量进程时清理。不会修改配置和日志，清理后可重新打开模拟器并启动实例。</p>
        {error && <p className="break-all rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive">{error}</p>}
        {result && <div className="space-y-1.5 rounded-lg border bg-background/40 p-3 text-xs">
          <p className={result.success ? "text-primary" : "text-amber-400"}>
            {result.success ? "所有模拟器进程和服务已关闭" : "清理完成，但仍有残留或失败项"}
            {result.elevated ? "（已尝试管理员权限清理）" : ""}
          </p>
          <p>已停止实例：{result.stopped_instances.length ? result.stopped_instances.join("、") : "无"}</p>
          <p>已关闭服务：{result.stopped_services.length ? result.stopped_services.map((item) => item.display_name || item.name).join("、") : "无"}</p>
          <p>已结束进程：{result.killed_processes.length ? result.killed_processes.map((item) => item.name).join("、") : "无"}</p>
          {result.remaining_processes.length > 0 && <p className="break-all text-amber-400">仍残留：{result.remaining_processes.map((item) => `${item.name} (${item.pid})`).join("、")}</p>}
          {result.failed.length > 0 && <div className="space-y-0.5 text-destructive">
            {result.failed.map((item, index) => <p key={`${item.target}-${index}`} className="break-all">{item.target}：{item.error}</p>)}
          </div>}
        </div>}
      </div>
      <DialogFooter>
        <Button variant="outline" disabled={busy} onClick={() => onOpenChange(false)}>{result ? "关闭" : "取消"}</Button>
        <Button variant="destructive" disabled={busy} onClick={() => void run()}>
          {busy ? <LoaderCircle className="animate-spin" /> : <PowerOff />}
          {busy ? "正在清理" : result ? "再次清理" : "确认关闭"}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
}
