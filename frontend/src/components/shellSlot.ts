import { createContext, use } from "react";

/** Where a screen's scope bar goes. `strip` says the shell draws its strip
 *  above this screen; `slot` is the strip's empty element, null until it is
 *  attached. Kept free of scope imports so the shell's entry chunk does not
 *  pull the bar in. */
export type ShellSlot = { strip: boolean; slot: HTMLElement | null };

export const ShellSlotContext = createContext<ShellSlot | null>(null);

export function useShellSlot(): ShellSlot | null {
  return use(ShellSlotContext);
}
