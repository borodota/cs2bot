@echo off
setlocal
cd /d "%~dp0"
call npm ci --no-fund --no-audit --ignore-scripts || exit /b 1
call npm run build || exit /b 1
call npm test || exit /b 1
go run ./tools/resources || exit /b 1
go test ./... || exit /b 1
set "CGO_ENABLED=0"
set "GOOS=windows"
set "GOARCH=amd64"
go build -trimpath -buildvcs=false -tags desktop,production -ldflags "-s -w -H windowsgui" -o downloads\DropDesk.exe . || exit /b 1
echo Built downloads\DropDesk.exe
