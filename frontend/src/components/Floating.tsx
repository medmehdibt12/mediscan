import { motion } from "framer-motion";
import { useRef, type ReactNode } from "react";

export interface FloatItem { id: string; x: number; y: number; depth: number; rot: number; delay: number; node: ReactNode; label: string }

/** Éléments flottants : légère lévitation, parallaxe à la souris, et chacun peut être attrapé et lancé (drag and drop). */
export function FloatingField({ items, className = "" }: { items: FloatItem[]; className?: string }) {
  const box = useRef<HTMLDivElement>(null);
  const onMove = (e: React.PointerEvent) => {
    const el = box.current;
    if (!el || e.pointerType === "touch") return;
    const r = el.getBoundingClientRect();
    el.style.setProperty("--mx", String(((e.clientX - r.left) / r.width - 0.5) * 2));
    el.style.setProperty("--my", String(((e.clientY - r.top) / r.height - 0.5) * 2));
  };
  return (
    <div ref={box} className={`floatfield ${className}`} onPointerMove={onMove} aria-hidden="true">
      {items.map((it) => (
        <motion.div
          key={it.id} className="floatitem" style={{ left: `${it.x}%`, top: `${it.y}%` }}
          drag dragConstraints={box} dragElastic={0.25} dragMomentum whileDrag={{ scale: 1.12, rotate: it.rot + 8, zIndex: 30, cursor: "grabbing" }}
          initial={{ opacity: 0, scale: 0.6 }} animate={{ opacity: 1, scale: 1 }} transition={{ delay: 0.15 + it.delay * 0.12, type: "spring", stiffness: 160, damping: 14 }}
          title={it.label}
        >
          <div className="parallax" style={{ ["--d" as string]: it.depth }}>
            <div className="bob" style={{ animationDelay: `${-it.delay * 1.3}s`, transform: `rotate(${it.rot}deg)` }}>{it.node}</div>
          </div>
        </motion.div>
      ))}
    </div>
  );
}
