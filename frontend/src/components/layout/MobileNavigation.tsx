import { useState } from "react";
import { NavLink } from "react-router-dom";
import type { LucideIcon } from "lucide-react";
import { Menu } from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import ThemeToggle from "@/components/ThemeToggle";
export default function MobileNavigation({ links }: { links: readonly (readonly [string, string, LucideIcon])[] }) {
  const [open, setOpen] = useState(false);
  const { logout } = useAuth();
  return <div className="mb-5 rounded-xl border bg-card p-3 md:hidden">
    <div className="flex items-center justify-between"><button aria-label="Navigation menu" aria-expanded={open} aria-controls="mobile-navigation" onClick={() => setOpen(!open)} className="flex min-h-11 items-center gap-2 px-2"><Menu size={20}/> Menu</button><ThemeToggle/></div>
    {open && <nav id="mobile-navigation" aria-label="Mobile navigation" className="grid gap-1 pt-3">{links.map(([to, label, Icon]) => <NavLink key={to} to={to} end onClick={() => setOpen(false)} className={({isActive}) => `flex min-h-11 items-center gap-3 rounded-lg px-3 ${isActive ? "bg-primary/10 text-primary" : "hover:bg-muted"}`}><Icon size={18}/>{label}</NavLink>)}<button onClick={logout} className="min-h-11 px-3 text-left text-rose-600">Log out of all devices</button></nav>}
  </div>;
}
