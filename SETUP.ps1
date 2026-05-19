# SETUP.ps1 — Crea repo GitHub e fa il primo push del Catasto Agent
# Esegui da PowerShell nella cartella catasto-agent:
#   cd "...\outputs\catasto-agent"
#   .\SETUP.ps1

Write-Host "=== Catasto Agent — Setup GitHub ===" -ForegroundColor Cyan

Write-Host ""
Write-Host "GitHub Personal Access Token (classic) — scopes: repo (full)" -ForegroundColor Yellow
$token = Read-Host "Incolla il tuo GitHub Token"
$username = Read-Host "Il tuo username GitHub"

# Crea repo su GitHub
Write-Host "`nCreazione repo GitHub..." -ForegroundColor Cyan
$headers = @{
    Authorization = "token $token"
    Accept        = "application/vnd.github.v3+json"
}
$body = @{
    name        = "urbicheck-catasto-agent"
    description = "Microservizio poligoni catastali AdE WFS — Urbicheck (tutta Italia)"
    private     = $false
    auto_init   = $false
} | ConvertTo-Json

try {
    $response = Invoke-RestMethod -Uri "https://api.github.com/user/repos" `
        -Method POST -Headers $headers -Body $body -ContentType "application/json"
    Write-Host "Repo creato: $($response.html_url)" -ForegroundColor Green
} catch {
    Write-Host "Repo già esistente o errore: $_" -ForegroundColor Yellow
}

$repoUrl = "https://${username}:${token}@github.com/${username}/urbicheck-catasto-agent.git"

# Git init e push
Write-Host "`nInizializzazione git..." -ForegroundColor Cyan
git init
git config user.email "loris.cresta@gmail.com"
git config user.name "Loris Cresta"
git branch -M main

git add main.py catasto_query.py requirements.txt Dockerfile railway.toml README.md SETUP.ps1 .gitignore

git commit -m "Initial commit — Catasto Agent Urbicheck

- FastAPI microservice per poligoni catastali AdE WFS INSPIRE
- Query per lat/lon (BBOX) e per riferimento catastale
- Funziona per tutta Italia (nessun dato locale)
- Deploy Railway ready"

git remote add origin $repoUrl
git push -u origin main

Write-Host ""
Write-Host "FATTO! Repo: https://github.com/$username/urbicheck-catasto-agent" -ForegroundColor Green
Write-Host ""
Write-Host "=== PROSSIMO STEP: Deploy su Railway ===" -ForegroundColor Cyan
Write-Host "1. https://railway.app → New Project → Deploy from GitHub repo" -ForegroundColor White
Write-Host "2. Seleziona 'urbicheck-catasto-agent'" -ForegroundColor White
Write-Host "3. Railway legge il Dockerfile → deploy automatico" -ForegroundColor White
Write-Host "4. Ottieni URL tipo: https://catasto-agent-xxx.up.railway.app" -ForegroundColor White
Write-Host ""
Write-Host "In Base44: imposta CATASTO_AGENT_URL = [url railway]" -ForegroundColor Yellow
