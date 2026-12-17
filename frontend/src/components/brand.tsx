export function Brand() {
  return <div className="flex items-center gap-3">
    <div aria-hidden="true" className="grid h-9 w-9 place-items-center rounded-xl bg-ink text-white">
      <span className="relative h-4 w-4 rounded-full border-2 border-white after:absolute after:-right-1 after:-top-1 after:h-2 after:w-2 after:rounded-full after:bg-emerald-300" />
    </div>
    <span className="text-[15px] font-semibold tracking-[-0.03em] text-ink">Botton Studio</span>
  </div>;
}
