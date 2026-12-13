import { useState, type ComponentProps } from "react";
import { Input } from "@/components/ui/input";
export default function PasswordField(props: ComponentProps<typeof Input>) {
  const [visible, setVisible] = useState(false);
  return <span className="flex items-center gap-2"><Input {...props} type={visible ? "text" : "password"} autoComplete="new-password"/><button type="button" aria-label={visible ? "Hide password" : "Show password"} aria-pressed={visible} onClick={() => setVisible(!visible)} className="min-h-11 px-2 text-sm">{visible ? "Hide" : "Show"}</button></span>;
}
