import { Icon } from "@/components/icon";

export function EmptyProjects({ onCreate }: { onCreate: () => void }) {
  return <section className="rounded-xl border border-line bg-white">
    <div className="flex items-center justify-between border-b border-line px-5 py-4 sm:px-6"><div><h2 className="text-sm font-semibold text-ink">Projetos recentes</h2><p className="mt-1 text-xs text-slate-400">Seus trabalhos vão aparecer aqui</p></div></div>
    <div className="flex min-h-[224px] flex-col items-center justify-center px-6 py-10 text-center"><div className="grid h-12 w-12 place-items-center rounded-xl bg-[#f3f6f3] text-slate-400"><Icon name="folder" className="h-5 w-5"/></div><h3 className="mt-4 text-sm font-semibold text-ink">Seu primeiro projeto começa aqui</h3><p className="mt-1.5 max-w-xs text-xs leading-5 text-slate-500">Crie um projeto para organizar as artes e preparar seus produtos.</p><button type="button" onClick={onCreate} className="mt-5 inline-flex items-center gap-2 rounded-lg bg-ink px-3.5 py-2.5 text-xs font-medium text-white transition hover:bg-[#293a35]"><Icon name="plus" className="h-3.5 w-3.5"/>Criar projeto</button></div>
  </section>;
}
