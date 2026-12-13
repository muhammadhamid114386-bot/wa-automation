import MobileNavigation from "./MobileNavigation";
import { NavLink, useLocation } from "react-router-dom";
import { useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { LayoutDashboard, ShoppingBag, Users, UtensilsCrossed, MessageCircle, MessagesSquare, CalendarClock, Settings, Sparkles, LogOut, Pizza, CreditCard, Sheet, KeyRound, PanelLeftClose, PanelLeftOpen, Bike, MessageSquareHeart } from "lucide-react";
import { apiGet, type WhatsAppConfig } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { ConnectionBadge } from "@/components/StatusBadge";
import ThemeToggle from "@/components/ThemeToggle";

const navigation = [["/dashboard", "Dashboard", LayoutDashboard], ["/orders", "Orders", ShoppingBag], ["/riders", "Delivery Riders", Bike], ["/feedback", "Feedback & Automation", MessageSquareHeart], ["/reservations", "Reservations", CalendarClock], ["/conversations", "Live Chat", MessagesSquare], ["/customers", "Customers", Users], ["/menu", "Menu", UtensilsCrossed], ["/whatsapp", "WhatsApp", MessageCircle], ["/google-sheets", "Google Sheets", Sheet], ["/billing", "Billing", CreditCard], ["/settings", "Restaurant Settings", Settings], ["/ai-settings", "AI Settings", Sparkles], ["/change-password", "Security", KeyRound]] as const;
export default function DashboardLayout({ children }: { children: ReactNode }) {
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("sidebar-collapsed") === "true");
  const { session, logout } = useAuth(); const location = useLocation();
  const waQuery = useQuery({ queryKey: ["whatsapp-config"], queryFn: () => apiGet<WhatsAppConfig>("/whatsapp/config"), refetchInterval: 20000 });
  return <div data-testid="dashboard-shell" className="noise-bg flex h-screen overflow-hidden bg-background text-foreground">
    <aside className={`subtle-scrollbar hidden h-screen shrink-0 flex-col overflow-y-auto border-r border-sidebar-border bg-sidebar transition-[width] duration-200 md:flex ${collapsed ? "w-20" : "w-60"}`}>
      <div className="flex items-center gap-3 border-b border-sidebar-border px-4 py-5">
        <div className="grid h-10 w-10 place-items-center rounded-xl bg-primary text-primary-foreground shadow-lg shadow-primary/25"><Pizza size={20} /></div>
        <div className={collapsed ? "hidden" : "min-w-0"}><p data-testid="restaurant-name" className="truncate font-heading font-bold">{session?.restaurant?.name}</p><p className="text-xs text-muted-foreground">AI Ordering</p></div>
      </div>
      <button aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} title={collapsed ? "Expand sidebar" : "Collapse sidebar"} onClick={() => setCollapsed(value => { localStorage.setItem("sidebar-collapsed", String(!value)); return !value; })} className="mx-3 mt-3 flex min-h-10 items-center justify-center gap-2 rounded-xl border border-border text-xs text-muted-foreground hover:bg-muted">{collapsed ? <PanelLeftOpen size={17}/> : <><PanelLeftClose size={17}/> Collapse menu</>}</button>
      <nav className="flex-1 space-y-1 px-3 py-5">{navigation.map(([to, label, Icon]) => <NavLink key={to} to={to} title={label} aria-label={label} data-testid={`nav-${label.toLowerCase().replaceAll(" ", "-")}`} className={({ isActive }) => `group relative flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-[background-color,color,transform] duration-200 hover:translate-x-0.5 ${isActive ? "bg-emerald-600/10 font-semibold text-emerald-700 dark:text-emerald-400" : "text-muted-foreground hover:bg-sidebar-accent hover:text-sidebar-foreground"}`}>{({ isActive }) => <><span className={`absolute left-0 top-1/2 h-5 w-0.5 -translate-y-1/2 rounded-full bg-emerald-600 transition-opacity ${isActive ? "opacity-100" : "opacity-0"}`} /><Icon size={18} className="shrink-0" />{!collapsed && label}</>}</NavLink>)}</nav>
      <div className="space-y-3 border-t border-sidebar-border p-4">
        <div className={collapsed ? "hidden" : "flex items-center justify-between rounded-xl bg-sidebar-accent px-3 py-2"}><span className="text-xs font-semibold text-muted-foreground">WhatsApp</span><ConnectionBadge status={waQuery.data?.status} /></div>
        <div className={`flex items-center ${collapsed ? "flex-col gap-2" : "justify-between"}`}><ThemeToggle /><button aria-label="Log out" title="Log out" data-testid="logout-button" onClick={logout} className="flex items-center gap-2 rounded-xl px-3 py-2 text-sm text-muted-foreground transition-colors hover:bg-rose-500/10 hover:text-rose-600"><LogOut size={16} />{!collapsed && "Log out"}</button></div>
      </div>
    </aside>
    <main key={location.pathname} className="subtle-scrollbar page-enter h-screen min-w-0 flex-1 overflow-y-auto p-5 md:p-8 lg:p-10"><div className="mb-6 flex items-center justify-between md:hidden"><p className="font-heading text-lg font-bold">{session?.restaurant?.name}</p><ConnectionBadge status={waQuery.data?.status} /></div><MobileNavigation links={navigation}/>{children}</main>
  </div>;
}
