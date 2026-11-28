@echo off
rem Unutulan sifreyi sifirlar (admin dahil). Kullanim: docker-sifre-sifirla.bat KULLANICI_ADI
rem Kullanici adi verilmezse kullanicilar listelenir. Docker Desktop acik olmali.
cd /d "%~dp0"
chcp 65001 >nul
if "%~1"=="" (
  docker compose exec -T app python -m app.reset_password
  pause
  exit /b 1
)
docker compose exec -T app python -m app.reset_password %1
if errorlevel 1 (pause & exit /b 1)
rem Yanlis deneme kilidi sunucu belleginde tutulur: uygulamayi yeniden baslatarak kaldir
docker compose restart app >nul
echo.
echo Sunucu yeniden baslatildi, 20-30 saniye sonra giris yapabilirsiniz.
pause
