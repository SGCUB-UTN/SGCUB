# Despliegue de SGCUB en la PC del club (Windows 11 Pro)

Guía de arquitectura y puesta en marcha de **SGCUB** en la PC del club (Ryzen 3 3200G, 8 GB RAM, SSD, Windows 11 Pro) para que pueda seguir usándose como PC de escritorio normal y, al mismo tiempo, el sistema quede disponible por internet para 1–5 usuarios simultáneos.

Se corre **de forma nativa en Windows** (sin Docker Desktop, para evitar el consumo de 2–3 GB de RAM de WSL2) y con **Servicios de Windows**, de modo que ante cualquier reinicio o corte de luz todo vuelva a arrancar solo.

---

## 1. Arquitectura de acceso desde internet (Vercel + Tailscale Funnel)

El **frontend** se aloja de forma gratuita en **Vercel** (`https://sgcub.clubuniversitariodeberisso.com` o `https://sgcub.vercel.app`), mientras que la **PC del club** corre únicamente el backend (Django + Waitress + `qcluster`), PostgreSQL y la carpeta de documentación (`C:\documentacion-padron`).

Para exponer la API y los archivos desde la PC del club sin abrir puertos en el router ni depender de una IP pública fija, **Tailscale Funnel** expone el puerto `8080` de Caddy bajo HTTPS (`https://<nombre-pc>.<red>.ts.net`), y la variable `VITE_API_URL` en Vercel apunta directamente a `https://<nombre-pc>.<red>.ts.net/api/` (sin doble salto por proxy ni límite de 4,5 MB en subidas).

---

## 2. Paso a paso de instalación en Windows 11 Pro

### Paso 1: Instalar el software base (una sola vez)

1. **PostgreSQL 15** para Windows (recomendado en la PC del club para coincidir con `postgres:15-alpine` del `docker-compose.yml`).
   * *Antes de instalar (sobre todo en tu PC de prueba):* abrí **PowerShell** y verificá si ya tenés uno corriendo en el puerto `5432`:
     ```powershell
     Get-NetTCPConnection -LocalPort 5432 -ErrorAction SilentlyContinue
     Get-Service *postgres*
     ```
     Si ya tenés otro PostgreSQL instalado (ej. `postgresql-x64-18`), podés usar ese mismo servicio sin instalar otro; solo recordá usar ese nombre exacto en `nssm` y en la ruta de `pg_dump.exe`.
   * Crear el usuario y la base de datos desde `psql -U postgres` o pgAdmin:
     ```sql
     CREATE USER sgcub_user WITH PASSWORD 'CAMBIAR_CLAVE_SEGURA';
     CREATE DATABASE sgcub_db OWNER sgcub_user;
     ```
2. **Python 3.12** (marcar **"Add Python to PATH"** durante la instalación).
3. **Node.js LTS** (solo se usa para recompilar el fallback offline cuando cambia el frontend; no queda corriendo en memoria).
4. **Caddy** (`caddy.exe`) y **NSSM** (`nssm.exe` — *Non-Sucking Service Manager*), copiados en `C:\tools\`.
5. **Tailscale** para Windows.

---

### Paso 2: Activar Tailscale Funnel y obtener la URL pública

1. Instalar **Tailscale** en Windows e iniciar sesión.
2. En **PowerShell como Administrador**, habilitar Funnel sobre el puerto `8080`:
   ```powershell
   tailscale funnel --bg 8080
   ```
   *(La primera vez te muestra un link para habilitar MagicDNS / HTTPS / Funnel en el panel web de Tailscale; aceptalo con un clic y volvé a ejecutar el comando).*
3. Ver la URL asignada:
   ```powershell
   tailscale funnel status
   ```
   Vas a obtener una URL fija como `https://<nombre-pc>.<red>.ts.net`.

*(Para una prueba rápida solo local antes de usar Tailscale, podés usar `http://localhost:8080` en los pasos siguientes).*

---

### Paso 3: Preparar el proyecto (`C:\sgcub`)

*(El archivo `Backend/SGCUB/settings.py` ya viene preparado en el repositorio para leer `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `SECURE_PROXY_SSL_HEADER` y `STATIC_ROOT`).*

1. **Crear carpetas base y copiar scripts de `deploy/windows/`:**
   ```powershell
   New-Item -ItemType Directory -Force -Path C:\tools, C:\documentacion-padron | Out-Null
   Copy-Item C:\sgcub\deploy\windows\Caddyfile C:\tools\Caddyfile
   Copy-Item C:\sgcub\deploy\windows\backup_sgcub.ps1 C:\tools\backup_sgcub.ps1
   Copy-Item C:\sgcub\deploy\windows\actualizar_sgcub.ps1 C:\tools\actualizar_sgcub.ps1
   ```

2. **Crear `C:\sgcub\.env`:**
   *(Reemplazar `<nombre-pc>.<red>.ts.net` por la URL que devolvió `tailscale funnel status` — sin `https://` en `ALLOWED_HOSTS`, con `https://` en `CORS` y `CSRF`).*
   ```env
   DB_NAME=sgcub_db
   DB_USER=sgcub_user
   DB_PASSWORD=CAMBIAR_CLAVE_SEGURA
   DB_HOST=127.0.0.1
   DB_PORT=5432

   DEBUG=False
   SECRET_KEY=CAMBIAR_CLAVE_LARGA_ALEATORIA
   ALLOWED_HOSTS=sgcub.clubuniversitariodeberisso.com,sgcub.vercel.app,<nombre-pc>.<red>.ts.net,localhost,127.0.0.1
   CORS_ALLOWED_ORIGINS=https://sgcub.clubuniversitariodeberisso.com,https://sgcub.vercel.app,http://localhost:8080
   CSRF_TRUSTED_ORIGINS=https://sgcub.clubuniversitariodeberisso.com,https://sgcub.vercel.app,http://localhost:8080

   ADMIN_DNI=12345678
   ADMIN_PASSWORD=CAMBIAR_AL_INGRESAR
   MEDIA_ROOT=C:/documentacion-padron
   BACKUP_DIR=C:/Users/Club/OneDrive/Backups_SGCUB

   EMAIL_HOST=smtp-relay.brevo.com
   EMAIL_PORT=587
   EMAIL_HOST_USER=TU_USUARIO_BREVO
   EMAIL_HOST_PASSWORD=TU_CLAVE_SMTP_BREVO
   EMAIL_USE_TLS=True
   DEFAULT_FROM_EMAIL=sgcub.notificaciones@gmail.com
   ```
   > **Importante:** En ejecución nativa sin Docker se usa **`MEDIA_ROOT`** (no `MEDIA_PATH`).
   >
   > **`BACKUP_DIR`** tiene que ser la misma carpeta que `$backupDir` en `backup_sgcub.ps1`. Si queda vacía, la fila de backup del inicio figura como *Sin configurar*.

3. **Instalar dependencias del backend, migrar y preparar estáticos:**
   ```powershell
   cd C:\sgcub\Backend
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   pip install -r requirements.txt waitress
   python manage.py migrate
   python manage.py collectstatic --noinput
   python manage.py create_initial_admin
   ```
   *(Opcional: si están migrando datos desde un `respaldo\sgcub.dump` previo, restaurarlo antes de levantar los servicios con `pg_restore -h 127.0.0.1 -U sgcub_user -d sgcub_db --no-owner --no-acl C:\sgcub\respaldo\sgcub.dump`).*

4. **Apuntar Vercel a la URL de Tailscale de la PC del club:**
   El frontend se despliega en Vercel (no se compila ni corre en la PC del club). En el proyecto de Vercel (**Settings → Environment Variables**), configurar `VITE_API_URL` con el hostname que devolvió `tailscale funnel status`:
   ```env
   VITE_API_URL=https://<nombre-pc>.<red>.ts.net/api/
   ```
   Luego desplegar (`npx vercel --prod` o vía GitHub Actions).

---

### Paso 4: Verificar `C:\tools\Caddyfile`

El archivo copiado desde `deploy/windows/Caddyfile` deja a Caddy escuchando en `:8080`, sirviendo `C:\documentacion-padron` (`/media/*`) y `staticfiles/` (`/static/*`), reenviando `/api/*` y `/admin/*` a Waitress (`127.0.0.1:8000`) y conservando el encabezado `X-Forwarded-Host` que envía Vercel.

---

### Paso 5: Registrar los Servicios de Windows (arranque automático)

Abrir **PowerShell como Administrador** y ejecutar *(si tu servicio de Postgres es versión 18, reemplazá `postgresql-x64-15` por `postgresql-x64-18`)*:

```powershell
# 1. Backend Django (Waitress)
C:\tools\nssm.exe install sgcub-backend "C:\sgcub\Backend\venv\Scripts\waitress-serve.exe" "--host=127.0.0.1 --port=8000 SGCUB.wsgi:application"
C:\tools\nssm.exe set sgcub-backend AppDirectory "C:\sgcub\Backend"
C:\tools\nssm.exe set sgcub-backend DependOnService postgresql-x64-15
C:\tools\nssm.exe set sgcub-backend Start SERVICE_AUTO_START

# 2. Tareas programadas (qcluster)
C:\tools\nssm.exe install sgcub-qcluster "C:\sgcub\Backend\venv\Scripts\python.exe" "manage.py qcluster"
C:\tools\nssm.exe set sgcub-qcluster AppDirectory "C:\sgcub\Backend"
C:\tools\nssm.exe set sgcub-qcluster DependOnService postgresql-x64-15
C:\tools\nssm.exe set sgcub-qcluster Start SERVICE_AUTO_START

# 3. Caddy (proxy + frontend estático)
C:\tools\nssm.exe install sgcub-caddy "C:\tools\caddy.exe" "run --config C:\tools\Caddyfile"
C:\tools\nssm.exe set sgcub-caddy Start SERVICE_AUTO_START

# 4. Iniciar todo
Start-Service sgcub-backend, sgcub-qcluster, sgcub-caddy
```

*(Si más adelante migran a Cloudflare Tunnel, desactivan Funnel con `tailscale funnel --bg off` e instalan `cloudflared.exe service install <TOKEN>` apuntando a `http://localhost:8080`).*

Con esto, todos los servicios arrancan automáticamente al prender Windows (sin necesidad de iniciar sesión en Windows ni abrir consolas) y se reinician solos si algún proceso se cerrara.

---

### Paso 6: Energía y cortes de luz

1. **Evitar que Windows se suspenda:**
   * *Configuración → Sistema → Energía y batería → Pantalla y suspensión* → con corriente alterna, poner **"Suspender después de: Nunca"** (el monitor sí puede apagarse normalmente).
2. **Recuperación automática ante cortes de luz (BIOS):**
   * En la BIOS de la PC, activar **Restore on AC Power Loss → Power On** (o *After Power Loss: Power On*).
3. **Tip opcional para la PC del club (8 GB RAM con 2 GB reservados a Vega):**
   * Si en la BIOS bajan *UMA Frame Buffer Size* de `2 GB` a `512 MB`, recuperan **1,5 GB de RAM** extra para Windows y las aplicaciones del día a día.

---

## 3. Backups automáticos en Google Drive o OneDrive

El script listo está en `C:\tools\backup_sgcub.ps1` (copiado de `deploy/windows/backup_sgcub.ps1`). Hace:
1. Dump comprimido de PostgreSQL (`pg_dump -F c`).
2. Limpieza de dumps con más de 30 días.
3. Copia incremental (`robocopy /MIR`) de `C:\documentacion-padron` verificando errores (`$LASTEXITCODE -ge 8`).
4. Registro del resultado (correcto o con error) en `backup_status.json`, dentro de `$backupDir`.

### Estado del backup en el sistema
En **Inicio → Alertas y tareas pendientes**, la fila *Backup de los datos* lee `BACKUP_DIR` y muestra:
- **Correcto:** fecha y tamaño del último dump.
- **Con errores:** el mensaje del último intento fallido (por ejemplo, `pg_dump falló con código 1`).
- **Desactualizado:** pasaron más de 36 h desde el último dump (la tarea no corrió: PC apagada, tarea deshabilitada, etc.).

Indica que el backup **se generó** en la carpeta; no puede confirmar que OneDrive o Google Drive ya lo hayan subido a la nube.

Antes de programarlo, **editar `C:\tools\backup_sgcub.ps1`** para ajustar:
- `$pgDump`: ruta de la versión instalada (`\15\` o `\18\`).
- `$env:PGPASSWORD`: la clave de `sgcub_user`.
- `$backupDir`: carpeta sincronizada de OneDrive o Google Drive del club.

> **Nota:** si la PC se reinicia sola tras un corte de luz, el dump local se genera igual en la carpeta, y se termina de subir a OneDrive/Google Drive cuando alguien inicia sesión en Windows.

*(Para restaurar un backup en caso de emergencia: `pg_restore -h 127.0.0.1 -U sgcub_user -d sgcub_db --clean --if-exists sgcub_FECHA.dump`).*

### Programar backup diario (Programador de tareas)
1. Abrir **Programador de tareas** (*Task Scheduler*) → **Crear tarea**.
2. En **General**: marcar **"Ejecutar tanto si el usuario inició sesión como si no"** y **"Ejecutar con los privilegios más altos"**.
3. En **Desencadenadores**: *Diariamente* a las **02:30 AM**.
4. En **Acciones**:
   * Programa/script: `powershell.exe`
   * Argumentos: `-NoProfile -ExecutionPolicy Bypass -File C:\tools\backup_sgcub.ps1`

---

## 4. Actualización automática nocturna desde `main`

El script listo está en `C:\tools\actualizar_sgcub.ps1` (copiado de `deploy/windows/actualizar_sgcub.ps1`). Revisa `origin/main`: si no hay commits nuevos termina al instante; si hay cambios, corre primero `backup_sgcub.ps1`, hace `git pull --ff-only`, y si hubo cambios en `Backend/` actualiza `requirements.txt`, corre `migrate` + `collectstatic` y reinicia `sgcub-backend` y `sgcub-qcluster`. *(El frontend se actualiza por separado en Vercel).*

### Programar actualización nocturna (Programador de tareas)
1. Abrir **Programador de tareas** → **Crear tarea** (marcando *"Ejecutar tanto si el usuario inició sesión como si no"* y *"privilegios más altos"*).
2. **Desencadenador:** *Diariamente* a las **00:00 AM** *(evita reiniciar el backend mientras los administrativos están operando de día)*.
3. **Acción:** `powershell.exe` con argumentos `-NoProfile -ExecutionPolicy Bypass -File C:\tools\actualizar_sgcub.ps1`.

*(Alternativa si necesitan despliegue inmediato al mergear: GitHub Actions Self-Hosted Runner en Windows — solo recomendable si el repositorio es privado).*

---

## 5. Cómo actualizar manualmente (si hace falta en el día)

```powershell
cd C:\sgcub
git pull origin main --ff-only

# Backend
cd C:\sgcub\Backend
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt waitress
python manage.py migrate
python manage.py collectstatic --noinput

# Reiniciar servicios de Python
Restart-Service sgcub-backend, sgcub-qcluster
```

---

## 6. Plan B offline en la PC del club (`http://localhost:8080`)

Si en el club se corta internet, el backend y PostgreSQL siguen funcionando localmente. Para poder abrir el sistema desde Chrome en esa PC sin internet:

1. Compilar una copia de `Frontend/SGCUB/dist/` apuntando a localhost (puede hacerse en otra PC con Node y copiar la carpeta `dist/` a `C:\sgcub\Frontend\SGCUB\dist\`):
   ```powershell
   cd Frontend\SGCUB
   $env:VITE_API_URL="http://localhost:8080/api/"
   npm run build
   ```
2. Verificar que `C:\sgcub\.env` incluya `http://localhost:8080` en `CORS_ALLOWED_ORIGINS` y `CSRF_TRUSTED_ORIGINS`.
3. `C:\tools\Caddyfile` ya sirve `C:\sgcub\Frontend\SGCUB\dist` en `:8080`. Guardando **`http://localhost:8080`** en favoritos de Chrome, pueden seguir operando en la PC principal aun sin internet.
