# build_docx.py 가 만든 docx 를 Word 로 열어 쪽을 다듬고 목차(쪽 번호)를 갱신해 저장한다. 확인용 PDF 도 낼 수 있다.
# Windows + Microsoft Word(데스크톱)가 있어야 한다.
#
#   powershell -ExecutionPolicy Bypass -File update_docx.ps1 -In <raw.docx> -Out <final.docx> [-Pdf <check.pdf>] [-Chapters "2,5"]
#
# 쪽 다듬기: 「다음 단락과 함께」 · 「줄 나누지 않음」은 Word 가 번호 앞에 검은 네모(편집 기호)를 그려
# 글머리 기호처럼 보이므로 쓰지 않는다. 대신 Word 로 쪽을 나눠 보고 아래 경우에만 그 앞에 페이지 나누기를 넣는다.
#   - 제목 · 소제목이 쪽 끝에 혼자(또는 주의 상자와만) 남았다
#   - 하위 항목(「- …」 · 「①」)을 이끄는 문단이 쪽 끝에 혼자 남았다
#   - 테두리 상자(주의 · 안내)가 두 쪽에 갈라졌다, 또는 상자 바로 뒤 그림이 다음 쪽으로 밀렸다
#   - 그림이 든 단계 문단의 글과 그림이 다른 쪽이다
#
# -Chapters "2,5": 그 장 안에서만 쪽을 다듬는다(patch_docx_chapters.py 로 그 장만 바꾼 파일). 장은 새 쪽에서 시작하므로
# 다른 장의 쪽 나누기는 그대로 맞다. 목차 · PDF 는 전체를 갱신한다. 부록 1 은 "A1".
param(
  [Parameter(Mandatory = $true)][string]$In,
  [Parameter(Mandatory = $true)][string]$Out,
  [string]$Pdf,
  [string]$Chapters
)
$ErrorActionPreference = 'Stop'
$wdPage = 3  # wdActiveEndPageNumber

# ── 시작 점검: Windows · Word ───────────────────────────────────────────
if ($env:OS -ne 'Windows_NT') { throw "이 스크립트는 Windows 에서만 돈다(Word COM 자동화)." }
if (-not (Test-Path -LiteralPath $In)) { throw "입력 파일이 없다: $In" }
try { $null = [type]::GetTypeFromProgID('Word.Application', $true) }
catch { throw "Microsoft Word(데스크톱)를 찾지 못했다 — Word 를 설치한 Windows PC 에서 돌린다. Word 없이 쓰려면 build_docx.py --update-fields-on-open 으로 만든 파일을 Word 에서 열 때 필드를 갱신한다." }

$InPath = (Resolve-Path -LiteralPath $In).Path
$OutPath = [System.IO.Path]::GetFullPath([System.IO.Path]::Combine((Get-Location).Path, $Out))
$PdfPath = if ($Pdf) { [System.IO.Path]::GetFullPath([System.IO.Path]::Combine((Get-Location).Path, $Pdf)) } else { $null }

function PageOf($doc, [int]$pos) { $doc.Range($pos, $pos).Information($wdPage) }
function IsBox($p) { $p.Borders.Item(-1).LineStyle -ne 0 }  # wdBorderTop
function IsContent($p) { ($p.Range.InlineShapes.Count -gt 0) -or ($p.Range.Text.Trim().Length -gt 0) }
function IsBreak($p) { $p.Range.Text -match "^\f" }

# 첫 문제 문단(그 앞에 페이지 나누기를 넣을 문단)의 번호. 없으면 0.
function FindProblem($doc, [int]$from = 1, [int]$to = 0) {
  $paras = $doc.Paragraphs
  $n = $paras.Count
  if ($to -le 0 -or $to -gt $n) { $to = $n }
  for ($i = $from; $i -le $to; $i++) {
    $p = $paras.Item($i)
    if (-not (IsContent $p)) { continue }
    $prev = if ($i -gt 1) { $paras.Item($i - 1) } else { $null }
    if ($prev -and (IsBreak $prev)) { continue }  # 이미 나눴다
    $r = $p.Range
    $sp = PageOf $doc $r.Start
    $ep = PageOf $doc ($r.End - 1)
    if ($p.OutlineLevel -le 3) {  # 장 · 절 제목과 절 안 소제목(개요 수준 3)
      # 제목 뒤 첫 단계 · 본문(주의 상자는 건너뛴다)이 다음 쪽이면 제목째 넘긴다
      for ($j = $i + 1; $j -le $n; $j++) { $q = $paras.Item($j); if ((IsContent $q) -and -not (IsBox $q)) { break } }
      if ($j -le $n -and (PageOf $doc $paras.Item($j).Range.Start) -gt $ep) { return @($i, 'HEAD ' + $r.Text.Trim()) }
      continue
    }
    if (-not (IsBox $p)) {
      # 하위 항목(「- …」 · 「①」)을 이끄는 문단이 쪽 끝에 혼자 남았다
      for ($j = $i + 1; $j -le $n; $j++) { $q = $paras.Item($j); if (IsContent $q) { break } }
      if ($j -le $n) {
        $q = $paras.Item($j)
        # 하위 항목 번호는 「①」 — 단계 번호 「1)」과 꼴이 달라 번호 문자열로 가린다
        $isChild = ($q.Range.Text -match '^- ') -or ($q.Range.ListFormat.ListString -match '^[①-⑳]$')
        $isChildToo = ($r.Text -match '^- ') -or ($r.ListFormat.ListString -match '^[①-⑳]$')
        if ($isChild -and -not $isChildToo -and (PageOf $doc $q.Range.Start) -gt $ep) { return @($i, 'LEAD ' + $r.Text.Trim()) }
      }
    }
    if ($r.InlineShapes.Count -gt 0 -and $r.Text.Trim().Length -gt 0 -and $sp -ne $ep) { return @($i, 'STEP+IMG ' + $r.Text.Trim()) }
    if (IsBox $p) {
      $k = $i
      while ($k -lt $n -and (IsBox $paras.Item($k + 1))) { $k++ }
      $endPage = PageOf $doc ($paras.Item($k).Range.End - 1)
      if ($endPage -ne $sp) { return @($i, 'BOX ' + $r.Text.Trim()) }
      # 상자 바로 뒤 그림(단계 문단 밖의 그림 = 상자가 가리키는 그림)이 다음 쪽으로 밀렸으면 상자째 넘긴다.
      # 그림만 든 문단의 글은 그림 자리 글자 「/」 또는 \x01 하나다 — 그림이 든 단계 문단(글 + 그림)은 상자의 그림이 아니다.
      for ($j = $k + 1; $j -le $n; $j++) {
        $q = $paras.Item($j)
        if ($q.Range.InlineShapes.Count -gt 0 -and ($q.Range.Text -replace '[\s/\x01]', '').Length -eq 0) { break }
        if ($q.Range.Text.Trim().Length -gt 0) { $j = $n + 1; break }
      }
      if ($j -le $n -and (PageOf $doc $paras.Item($j).Range.Start) -gt $endPage) { return @($i, 'BOX+IMG ' + $r.Text.Trim()) }
      $i = $k
    }
  }
  return @(0, '')
}

# 페이지 나누기만 든 문단이 쪽 맨 위에 오면(앞 내용이 앞 쪽 끝까지 꽉 찼으면) 빈 쪽이 하나 생긴다 — 그 문단을 지운다.
function RemoveStrayBreaks($doc, [int]$from = 2, [int]$to = 0) {
  $paras = $doc.Paragraphs
  if ($to -le 0 -or $to -gt $paras.Count) { $to = $paras.Count }
  for ($i = $to; $i -ge [Math]::Max(2, $from); $i--) {
    $p = $paras.Item($i)
    if (-not (IsBreak $p) -or (IsContent $p)) { continue }
    for ($j = $i - 1; $j -ge 1; $j--) { if (IsContent $paras.Item($j)) { break } }
    if ($j -lt 1) { continue }
    if ((PageOf $doc $p.Range.Start) -gt (PageOf $doc ($paras.Item($j).Range.End - 1))) {
      "remove page break at paragraph $i (blank page)"
      $p.Range.Delete() | Out-Null
    }
  }
}

# 고른 장의 문단 범위 — @(장 제목 문단 번호, 다음 장 제목 앞 문단 번호). 뒤 장부터 다듬도록 뒤에서부터 돌려준다.
function ChapterRanges($doc, [string]$keys) {
  $want = @($keys -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ })
  $heads = @()
  $i = 0
  foreach ($p in $doc.Paragraphs) {
    $i++
    if ($p.OutlineLevel -ne 1) { continue }
    $m = [regex]::Match($p.Range.Text.Trim(), '^(부록\s*)?(\d+)\.\s')
    if ($m.Success) {
      $key = $(if ($m.Groups[1].Success) { 'A' } else { '' }) + $m.Groups[2].Value  # 「,」가 「+」보다 먼저 묶이므로 따로 계산한다
      $heads += , @($i, $key)
    }
  }
  $n = $doc.Paragraphs.Count
  $out = @()
  for ($h = 0; $h -lt $heads.Count; $h++) {
    if ($want -notcontains $heads[$h][1]) { continue }
    $end = if ($h + 1 -lt $heads.Count) { $heads[$h + 1][0] - 1 } else { $n }
    $out += , @($heads[$h][0], $end, $heads[$h][1])
  }
  foreach ($k in $want) { if (-not ($out | Where-Object { $_[2] -eq $k })) { throw "장 $k 의 제목을 찾지 못했다" } }
  , @($out | Sort-Object { $_[0] } -Descending)
}

# 제목 앞에 페이지 나누기를 넣은 뒤, 제목과 그 뒤 첫 내용 사이에 남은 페이지 나누기를 지운다. 지운 개수를 돌려준다.
# (첫 단계 앞에 먼저 넣은 나누기가 남으면 제목만 있는 쪽이 생긴다. 제목째 넘기면 단계 앞 나누기는 필요 없다.)
function RemoveBreaksAfterHead($doc, [int]$head) {
  $paras = $doc.Paragraphs
  $removed = 0
  $j = $head + 1
  while ($j -le $paras.Count) {
    $q = $paras.Item($j)
    if ((IsBreak $q) -and -not (IsContent $q)) { $q.Range.Delete() | Out-Null; $removed++; continue }
    if ((IsContent $q) -and -not (IsBox $q)) { break }
    $j++
  }
  $removed
}

function InsertBreakBefore($doc, [int]$i) {
  $doc.Paragraphs.Item($i).Range.InsertParagraphBefore()
  $np = $doc.Paragraphs.Item($i)
  $np.Range.ListFormat.RemoveNumbers()
  $np.Reset()                       # 물려받은 테두리 · 들여쓰기 등 문단 서식 지우기
  $np.Style = $doc.Styles.Item(-1)  # wdStyleNormal
  $np.Range.Font.Reset()
  $np.SpaceBefore = 0; $np.SpaceAfter = 0
  $np.Range.InsertBefore([string][char]12)  # 페이지 나누기
}

# 사용자가 Word 를 열어 두었으면 COM 이 그 창에 붙을 수 있다 — 그러면 아무것도 하지 않고 멈춘다(사용자 창에서 문서를 열고 닫지 않는다).
# 이 스크립트가 띄운 Word 에 사용자가 다른 파일을 열면(Windows 는 떠 있는 Word 로 파일을 보낸다) 그 Word 는 사용자 것이 된다 —
# 그래서 끝낼 때 문서가 하나라도 남아 있으면 끄지 않고 창을 보이게 둔다.
$before = @(Get-Process WINWORD -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
$word = New-Object -ComObject Word.Application
$ownWord = @(Get-Process WINWORD -ErrorAction SilentlyContinue | Where-Object { $before -notcontains $_.Id }).Count -gt 0
if (-not $ownWord) {
  [System.Runtime.InteropServices.Marshal]::ReleaseComObject($word) | Out-Null
  throw "이미 열린 Word 에 붙었다 — Word 를 모두 닫고 다시 돌린다(열린 문서는 건드리지 않았다)"
}
$word.Visible = $false
$word.DisplayAlerts = 0
"이 스크립트가 끝날 때까지 다른 Word 파일을 열지 않는다 — 열면 숨은 이 Word 로 열린다"
$doc = $null
try {
  $doc = $word.Documents.Open($InPath, $false, $false)
  foreach ($toc in $doc.TablesOfContents) { $toc.Update() }
  # RemoveStrayBreaks 는 쪽 나누기를 다 넣은 뒤 한 번만 부른다 — 먼저 부르면 그 뒤에 넣은 나누기로 배치가 바뀌어,
  # 지운 자리(장 앞 나누기)의 장 제목이 앞 장 끝에 붙는다.
  if ($Chapters) {
    # 고른 장만 — 뒤 장부터 다듬어야 앞 장의 문단 번호가 흔들리지 않는다
    $ranges = ChapterRanges $doc $Chapters
    foreach ($rg in $ranges) {
      $from = $rg[0]; $to = $rg[1]
      "chapter " + $rg[2] + ": paragraphs $from - $to"
      for ($round = 1; $round -le 30; $round++) {
        $doc.Repaginate()
        $found = FindProblem $doc $from $to
        if ($found[0] -eq 0) { break }
        $t = [string]$found[1]
        "break before paragraph " + $found[0] + ": " + $t.Substring(0, [Math]::Min(48, $t.Length))
        InsertBreakBefore $doc $found[0]
        $to++
        if ($t.StartsWith('HEAD')) { $to -= (RemoveBreaksAfterHead $doc ($found[0] + 1)) }
      }
      $rg[1] = $to
    }
  } else {
    for ($round = 1; $round -le 30; $round++) {
      $doc.Repaginate()
      $found = FindProblem $doc
      if ($found[0] -eq 0) { break }
      $t = [string]$found[1]
      "break before paragraph " + $found[0] + ": " + $t.Substring(0, [Math]::Min(48, $t.Length))
      InsertBreakBefore $doc $found[0]
      if ($t.StartsWith('HEAD')) { RemoveBreaksAfterHead $doc ($found[0] + 1) | Out-Null }
    }
  }
  $doc.Repaginate()
  foreach ($toc in $doc.TablesOfContents) { $toc.Update() }
  $doc.Repaginate()
  if ($Chapters) { foreach ($rg in $ranges) { RemoveStrayBreaks $doc $rg[0] $rg[1] } } else { RemoveStrayBreaks $doc }
  $doc.Repaginate()
  foreach ($toc in $doc.TablesOfContents) { $toc.Update() }
  $doc.SaveAs2($OutPath, 16)   # wdFormatXMLDocument (.docx)
  if ($PdfPath) { $doc.ExportAsFixedFormat($PdfPath, 17) }   # wdExportFormatPDF
  "pages: " + $doc.ComputeStatistics(2)
  $doc.Close($false)
  $doc = $null
}
finally {
  try {
    # 중간에 실패하면 이 스크립트가 연 문서가 남아 아래에서 창이 보이게 된다 — 먼저 닫는다
    if ($doc) { try { $doc.Close($false) } catch { } }
    if ($word.Documents.Count -eq 0) { $word.Quit() }
    else { $word.Visible = $true; "다른 문서가 이 Word 로 열려 있어 끄지 않고 창을 보이게 둔다" }
  } catch { "Word 를 끄지 못했다(사용 중) — 그대로 둔다: " + $_.Exception.Message }
  [System.Runtime.InteropServices.Marshal]::ReleaseComObject($word) | Out-Null
}
