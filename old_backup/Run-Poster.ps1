# JARVIS_AI Poster
$Done=@(Get-Content "$Data\chrome\da_dang.txt" -ErrorAction SilentlyContinue); Get-Content "$Data\chrome\groups.txt" -ErrorAction SilentlyContinue | Where-Object { $_ -and ($_ -notin $Done) } | ForEach-Object { Start-Process $_; Add-Content "$Data\chrome\da_dang.txt" $_; Start-Sleep 5 }
