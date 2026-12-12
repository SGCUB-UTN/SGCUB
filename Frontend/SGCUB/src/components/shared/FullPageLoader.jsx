// Pantalla completa de carga mientras se verifica la sesión
export default function FullPageLoader({ text = 'Verificando sesión...' }) {
  return (
    <div className="w-full min-h-screen flex items-center justify-center bg-background">
      <div className="flex flex-col items-center gap-3 text-on-surface-variant" role="status">
        <span className="size-7 rounded-full border-[3px] border-current border-t-transparent animate-spin" aria-hidden="true" />
        <p className="text-base">{text}</p>
      </div>
    </div>
  )
}
