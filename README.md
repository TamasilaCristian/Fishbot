[README_BUILD_EXE_RO.txt](https://github.com/user-attachments/files/36945689/README_BUILD_EXE_RO.txt)
VERZUM VISUAL ANALYZER — construire EXE Windows fără Python instalat pe PC-ul tău

Acest pachet folosește GitHub Actions pentru a compila aplicația pe un runner Windows.
Nu trebuie să instalezi Python pe calculatorul pe care vei rula EXE-ul.

PAȘI:
1. Creează un cont GitHub dacă nu ai deja: https://github.com/
2. Creează un repository nou (New repository). Poate fi Private.
3. În repository, folosește Add file > Upload files și încarcă TOATE fișierele din acest pachet, inclusiv folderul .github/workflows.
   Important: fișierul build-windows.yml trebuie să ajungă în .github/workflows/build-windows.yml.
4. Deschide fila Actions din repository.
5. Alege workflow-ul "Build Windows EXE" și apasă Run workflow.
6. Așteaptă să se termine cu verde (Success).
7. Deschide execuția reușită și descarcă artifact-ul "VerzumVisualAnalyzer-Windows".
8. Dezarhivează artifact-ul. În interior găsești VerzumVisualAnalyzer.exe.

RULARE:
- Dublu-click pe VerzumVisualAnalyzer.exe.
- În această versiune, aplicația pornește dintr-o fereastră de consolă ascunsă și așteaptă calea videoclipului ca argument.
- Pentru a o folosi simplu, trage fișierul video peste EXE doar dacă Windows permite transmiterea argumentului prin drag-and-drop; dacă nu, următoarea versiune trebuie să aibă buton Browse pentru alegerea videoclipului.

NOTĂ IMPORTANTĂ:
Aceasta este o unealtă de analiză offline a videoclipurilor; nu controlează jocul și nu apasă taste în Metin2.
GitHub va compila executabilul pentru Windows. SmartScreen/antivirusul poate afișa avertismente pentru un EXE personalizat fără semnătură digitală; descarcă-l doar din propriul repository și verifică-l înainte de rulare.
