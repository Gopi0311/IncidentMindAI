import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bell, Check, CheckCheck, ShieldCheck, X } from 'lucide-react';
import {
  getNotifications,
  markAllNotificationsRead,
  markNotificationRead,
} from '../../api/client';
import { useOrg } from '../../hooks/useOrg';
import type { InAppNotification } from '../../types/incident';
import { formatDateTime } from '../../utils/format';

export function NotificationBell({ refreshTick }: { refreshTick: number }) {
  const { activeOrgId } = useOrg();
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<InAppNotification[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [loading, setLoading] = useState(false);
  const [reloadNonce, setReloadNonce] = useState(0);
  const panelRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!activeOrgId) return undefined;
    const controller = new AbortController();

    async function load() {
      try {
        const res = await getNotifications({ per_page: 20 }, controller.signal);
        if (controller.signal.aborted) return;
        setItems(res.items);
        setUnreadCount(res.unread_count);
      } catch {
        // Non-blocking header poll
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }

    void load();
    const timer = window.setInterval(() => {
      void load();
    }, 25000);

    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [activeOrgId, refreshTick, reloadNonce]);

  useEffect(() => {
    if (!open) return undefined;
    const handleOutside = (e: MouseEvent) => {
      if (panelRef.current && !panelRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', handleOutside);
    return () => document.removeEventListener('mousedown', handleOutside);
  }, [open]);

  const handleToggle = () => {
    const next = !open;
    setOpen(next);
    if (next) {
      setLoading(true);
      setReloadNonce((n) => n + 1);
    }
  };

  const handleMarkRead = async (id: number) => {
    try {
      await markNotificationRead(id);
      setItems((prev) =>
        prev.map((item) => (item.id === id ? { ...item, is_read: true } : item))
      );
      setUnreadCount((c) => Math.max(0, c - 1));
    } catch {
      // Ignore transient error
    }
  };

  const handleMarkAllRead = async () => {
    try {
      await markAllNotificationsRead();
      setItems((prev) => prev.map((item) => ({ ...item, is_read: true })));
      setUnreadCount(0);
    } catch {
      // Ignore transient error
    }
  };

  if (!activeOrgId) return null;

  return (
    <div className="relative" ref={panelRef}>
      <button
        type="button"
        onClick={handleToggle}
        aria-label="Open notifications"
        className="relative inline-flex items-center justify-center h-9 w-9 rounded-lg border border-slate-700/80 bg-slate-900/80 hover:bg-slate-800 text-slate-200 transition-colors cursor-pointer"
      >
        <Bell className="h-4 w-4 text-cyan-300" />
        {unreadCount > 0 && (
          <span className="absolute -top-1.5 -right-1.5 min-w-[18px] h-[18px] rounded-full bg-cyan-500 px-1 text-[10px] font-bold text-slate-950 flex items-center justify-center shadow">
            {unreadCount > 99 ? '99+' : unreadCount}
          </span>
        )}
      </button>

      {open && (
        <div className="absolute right-0 mt-2 w-80 sm:w-96 rounded-2xl border border-slate-700/90 bg-[#0b1324] shadow-2xl z-50 overflow-hidden">
          <div className="flex items-center justify-between px-4 py-3 border-b border-slate-800 bg-slate-950/70">
            <div className="flex items-center gap-2">
              <Bell className="h-4 w-4 text-cyan-400" />
              <h3 className="text-xs font-semibold text-white uppercase tracking-wider">
                Notifications ({unreadCount} unread)
              </h3>
            </div>
            <div className="flex items-center gap-2">
              {unreadCount > 0 && (
                <button
                  type="button"
                  onClick={() => void handleMarkAllRead()}
                  className="inline-flex items-center gap-1 text-[11px] font-medium text-cyan-300 hover:text-cyan-200 cursor-pointer"
                >
                  <CheckCheck className="h-3.5 w-3.5" />
                  Mark all read
                </button>
              )}
              <button
                type="button"
                onClick={() => setOpen(false)}
                aria-label="Close notifications"
                className="text-slate-400 hover:text-white cursor-pointer"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          </div>

          <div className="max-h-96 overflow-y-auto divide-y divide-slate-800/70">
            {loading && items.length === 0 ? (
              <p className="p-4 text-xs text-slate-400 text-center">Loading notifications...</p>
            ) : items.length === 0 ? (
              <div className="p-6 text-center text-xs text-slate-400 space-y-1">
                <ShieldCheck className="h-5 w-5 text-slate-600 mx-auto" />
                <p>No notifications yet in this organization.</p>
              </div>
            ) : (
              items.map((n) => (
                <div
                  key={n.id}
                  className={`p-3.5 text-xs space-y-1.5 transition-colors ${
                    n.is_read ? 'bg-transparent opacity-75' : 'bg-cyan-500/5'
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <span className="font-semibold text-white leading-snug">{n.title}</span>
                    {!n.is_read && (
                      <button
                        type="button"
                        onClick={() => void handleMarkRead(n.id)}
                        title="Mark read"
                        className="shrink-0 rounded border border-cyan-500/40 bg-cyan-500/10 p-1 text-cyan-300 hover:bg-cyan-500/20 cursor-pointer"
                      >
                        <Check className="h-3 w-3" />
                      </button>
                    )}
                  </div>
                  <p className="text-slate-300 leading-relaxed">{n.message}</p>
                  <div className="flex items-center justify-between gap-2 pt-1 text-[10px] text-slate-500">
                    <span>{formatDateTime(n.created_at)}</span>
                    <div className="flex items-center gap-2">
                      {n.approval_id && (
                        <Link
                          to="/approvals"
                          onClick={() => setOpen(false)}
                          className="text-cyan-300 hover:text-cyan-200 font-medium"
                        >
                          Approval Center →
                        </Link>
                      )}
                      {n.incident_id && (
                        <Link
                          to={`/incidents/${n.incident_id}`}
                          onClick={() => setOpen(false)}
                          className="text-cyan-300 hover:text-cyan-200 font-medium"
                        >
                          Incident →
                        </Link>
                      )}
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}
