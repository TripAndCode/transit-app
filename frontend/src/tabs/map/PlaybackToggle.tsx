import { useTranslation } from "react-i18next";
import { Clapperboard } from "lucide-react";

/** Switches the map between the trips reporting now and a playback of the
 *  day. It replaces what the map shows rather than reframing it, so it sits
 *  with the map's other actions in the bar under it, not over the map. */
export function PlaybackToggle({ active, onToggle }: { active: boolean; onToggle: () => void }) {
  const { t } = useTranslation();
  return (
    <button type="button" className="btn btn--ghost btn--sm" aria-pressed={active} onClick={onToggle}>
      <Clapperboard size={14} aria-hidden="true" />
      {t(active ? "operations.playback.toggle_off" : "operations.playback.toggle_on")}
    </button>
  );
}
