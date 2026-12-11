import { useRef, type ReactNode } from "react";
import { useInView } from "../../hooks/useInView";

/**
 * Wraps a section that enters as it scrolls into view. Content is always in
 * the DOM and fully visible at rest -- only a `.reveal` transform (never
 * `opacity: 0`) animates in, so a viewer without JS, with reduced motion, or
 * ahead of the observer's first callback still sees the real content
 * immediately.
 *
 * The section's own children must not stack entrance animations of their
 * own: this wrapper is their entrance, and a bar that also grows or a
 * number that also fades inside it plays the same arrival twice.
 */
export function RevealSection({ children }: { children: ReactNode }) {
  const ref = useRef<HTMLDivElement | null>(null);
  const inView = useInView(ref);

  return (
    <div ref={ref} className={`reveal${inView ? " reveal--in" : ""}`}>
      {children}
    </div>
  );
}
