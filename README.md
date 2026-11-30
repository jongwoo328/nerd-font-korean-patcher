# Nerd Font Korean Patcher

베이스 폰트의 한글을 원하는 폰트로 바꾸고 필요하면 Nerd Fonts 아이콘을 추가합니다. 결과를 개인용 정적 TTF로 저장합니다.

## Docker Hub 이미지로 실행

결과 TTF는 호스트의 `output/`에 저장합니다.
예시의 입력 파일명은 준비한 TTF에 맞춰 바꾸세요. [Docker Hub 이미지](https://hub.docker.com/r/jongwoo328/nerd-font-korean-patcher)

```sh
mkdir -p input output
# input/에 베이스 TTF와 한글 TTF를 넣습니다.
docker run --rm --network none \
  --user "$(id -u):$(id -g)" \
  -v "$PWD/input:/in:ro" -v "$PWD/output:/out" \
  jongwoo328/nerd-font-korean-patcher:latest \
  --base-font /in/base-regular.ttf \
  --hangul-font /in/hangul-regular.ttf \
  --family "Example Code Nerd" \
  --output /out/ExampleCodeNerd-Regular.ttf
```

### 소스에서 Docker 이미지 빌드

소스에서 직접 빌드하려면 프로젝트 루트에서 아래 명령을 실행합니다. 위 실행 예시의 이미지 이름을 `nerd-font-korean-patcher`로 바꾸면 로컬 이미지를 씁니다.

```sh
docker build -t nerd-font-korean-patcher .
```

## 로컬 Python으로 실행

Python 3.11 이상과 `uv`가 필요합니다. 아이콘도 새로 패치하려면 Docker 데몬을 실행합니다.

```sh
uv run --locked python patch.py \
  --base-font input/base-regular.ttf \
  --hangul-font input/hangul-regular.ttf \
  --family "Example Code Nerd" \
  --output output/ExampleCodeNerd-Regular.ttf
```

## 아이콘 패치 건너뛰기

기본 동작은 베이스에 Nerd Fonts 아이콘을 추가하는 것입니다. 이미 패치한 TTF를 쓰거나 새 아이콘 없이 한글만 바꾸려면 `--base-font`에 원하는 TTF를 넣고 `--skip-patch`를 붙이세요. 베이스에 있던 아이콘은 그대로 유지합니다. 로컬 Python에서 이 옵션을 쓰면 Docker 없이 빌드합니다.

```sh
uv run --locked python patch.py \
  --base-font input/patched-regular.ttf \
  --skip-patch \
  --hangul-font input/hangul-regular.ttf \
  --family "Example Code Nerd" \
  --output output/ExampleCodeNerd-Regular.ttf
```

Docker에서도 같은 옵션을 씁니다.

## 아이콘 크기

기본값은 일반 Nerd Fonts 크기입니다. 아이콘의 전진 폭은 영문 한 칸이지만 윤곽이 칸 밖으로 나올 수 있습니다. 새 아이콘을 한 칸 안에 맞추려면 `--single-width-glyphs`를 붙이세요. `--skip-patch`를 쓰면 기존 아이콘의 크기를 유지합니다.

## 한글 폭

기본값은 한글용 폰트의 전진 폭을 유지합니다. 두 폰트의 UPM이 다르면 베이스에 맞춰 단위만 환산합니다.

터미널의 칸에 맞추려면 `--fit-hangul-to-grid`를 붙이세요. 완성형 한글, 표시용 호환 자모, 괄호·원문자 한글은 영문 두 칸에 맞추고 표시용 반각 한글은 한 칸에 맞춥니다. 조합용 자모와 방점은 한글용 폰트의 전진 폭을 사용합니다.

이 옵션은 현재 소스에서 빌드한 이미지나 로컬 Python 실행에서 쓸 수 있습니다. Docker Hub의 `2.2.0` 이미지는 두 칸·한 칸 조정을 기본으로 적용합니다.

## 여러 스타일 병렬 빌드

`--base-font`와 `--output`을 스타일마다 같은 순서로 지정합니다. 스타일별로 한글 폰트를 다르게 쓰려면 `--hangul-font`도 같은 순서로 지정합니다. `--jobs`로 동시에 빌드할 스타일 수를 제한합니다. 기본값은 1입니다. Docker에서도 같은 옵션을 사용합니다.

스타일마다 따로 빌드하고 한 작업이 끝나면 다음 스타일을 시작합니다. `--jobs`를 입력 스타일 수보다 크게 설정해도 실제 동시 작업 수는 늘지 않습니다. 

```sh
uv run --locked python patch.py --jobs 2 \
  --base-font input/base-regular.ttf \
  --hangul-font input/hangul-regular.ttf \
  --output output/ExampleCodeNerd-Regular.ttf \
  --base-font input/base-bold.ttf \
  --hangul-font input/hangul-bold.ttf \
  --output output/ExampleCodeNerd-Bold.ttf \
  --family "Example Code Nerd"
```

`--hangul-font`를 한 번만 지정하면 모든 스타일에서 그 파일을 공유합니다. 두 번 이상 지정할 때는 베이스마다 하나씩 지정해야 합니다.

`--skip-patch`를 지정하면 배치의 모든 스타일에서 아이콘 패치를 건너뜁니다. 각 TTF는 검증을 통과하는 대로 저장합니다.

## TTC에서 한글 폰트 선택하기

한글용 폰트가 TTC라면 `--hangul-font`에 TTC 경로를 넣고 `--hangul-family`에 해당 TTC에 들어 있는 실제 패밀리 이름을 지정합니다. 지정한 패밀리 안에서 베이스와 같은 스타일을 고릅니다. 여러 TTC를 쓰면 하나의 `--hangul-family` 이름을 모든 TTC에 적용합니다. Docker에서도 같은 옵션을 씁니다.

```sh
uv run --locked python patch.py \
  --base-font input/base-regular.ttf \
  --hangul-font input/hangul-collection.ttc \
  --hangul-family "Example Hangul" \
  --family "Example Code Nerd" \
  --output output/ExampleCodeNerd-Regular.ttf
```

## CLI 옵션

Docker와 로컬 Python에서 같은 옵션을 씁니다.

| 옵션 | 필수 여부 | 쓰임 |
| --- | --- | --- |
| `--base-font <경로>` | 필수 | 베이스 TTF입니다. 이미 Nerd Fonts가 적용된 TTF도 쓸 수 있습니다. 여러 스타일을 빌드하려면 스타일마다 한 번씩 지정합니다. |
| `--hangul-font <경로>` | 필수 | 한글을 가져올 TTF 또는 TTC입니다. 하나를 지정해 공유하거나 베이스마다 하나씩 같은 순서로 지정합니다. |
| `--hangul-family <이름>` | TTC를 쓸 때 필수 | 모든 한글용 TTC에 적용할 패밀리 이름입니다. 각 TTC에서 베이스와 같은 스타일을 고릅니다. TTF는 파일 자체가 서체를 지정합니다. |
| `--family <이름>` | 필수 | 생성할 폰트의 패밀리 이름입니다. 여러 스타일을 빌드하면 모두 이 이름을 씁니다. |
| `--output <경로>` | 필수 | 결과 TTF를 저장할 경로입니다. 베이스로 쓸 파일마다 서로 다른 경로를 같은 순서로 지정합니다. |
| `--skip-patch` | 선택 | Nerd Fonts 패치를 건너뜁니다. 기존 아이콘을 유지하고 한글만 교체합니다. |
| `--single-width-glyphs` | 선택 | 새로 추가하는 아이콘의 윤곽을 영문 한 칸 안에 맞춥니다. 생략하면 일반 Nerd Fonts 크기를 사용합니다. |
| `--fit-hangul-to-grid` | 선택 | 완성형 한글 등을 영문 두 칸에 맞추고 반각 한글은 한 칸에 맞춥니다. 생략하면 한글용 폰트의 폭을 유지합니다. |
| `--jobs <개수>` | 선택 | 동시에 빌드할 최대 스타일 수입니다. 기본값은 `1`이며 양의 정수를 받습니다. |
| `--patcher-image <이미지>` | 선택 | 로컬 Python에서 새로 아이콘을 패치할 때 쓰는 Docker 이미지를 바꿉니다. 기본값은 `nerdfonts/patcher:4.22.1`입니다. |
| `-h`, `--help` | 선택 | 도움말을 출력하고 종료합니다. |
| `--extended-jamo` | 선택 · 호환용 | 옛 명령과의 호환을 위해 받습니다. 확장 자모는 한글용 폰트가 지원하는 범위에서 포함하므로 이 옵션은 현재 동작에 영향을 주지 않습니다. |

## 입력과 출력

- 베이스에는 정적 TrueType TTF를 씁니다.
- 베이스의 출력 가능한 ASCII 문자는 모두 전진 폭이 같아야 합니다. 이 폭을 영문 한 칸의 기준으로 삼습니다.
- 베이스에 이미 한글이 있으면 지정한 한글용 폰트의 글리프로 교체합니다.
- 한글용 폰트에는 정적 TrueType 기반 TTF나 TTC를 씁니다. 비례폭도 지원합니다. TTF는 지정한 파일을 사용합니다. TTC를 쓸 때는 `--hangul-family`가 필수입니다. 지정한 패밀리에서 베이스의 스타일에 맞는 서체를 고릅니다.
- Unicode의 `Hangul` 스크립트에 속한 문자는 한글용 폰트에서 가져옵니다. 완성형 음절과 자모, 옛한글 자모, 방점, 괄호·원문자 한글 및 반각 한글이 포함됩니다. 한글용 폰트에 기본 현대 한글이나 베이스에 있던 한글이 빠져 있으면 누락된 코드포인트를 보여 주고 빌드를 중단합니다.
- 새 Nerd Fonts 아이콘의 전진 폭은 영문 한 칸입니다.
- 한글을 제외한 베이스 문자의 유니코드 매핑과 폭은 그대로 둡니다. 아이콘 패치를 실행할 때는 베이스에 없는 Private Use Area 코드포인트만 추가합니다. 한글용 폰트의 OpenType 기능과 베이스의 비한글 OpenType 기능도 함께 병합합니다.
- `--family`는 필수입니다. Regular, Bold, Italic 등은 같은 패밀리 이름과 서로 다른 출력 파일을 사용합니다. 빌드에 성공하면 지정한 출력 파일을 원자적으로 교체합니다.

**터미널용으로는 고정폭 베이스와 고정폭 한글 폰트 조합을 권장합니다.** 비례폭 한글 폰트도 병합할 수 있습니다. `--fit-hangul-to-grid`로 폭을 맞출 때도 글자 모양과 기준선은 유지합니다. 글자가 칸보다 넓으면 이웃 칸에 걸쳐 보일 수 있습니다. 폭이나 기준선 차이로 자간과 높이가 어색해 보일 수도 있습니다.

[공식 Nerd Fonts 패처](https://github.com/ryanoasis/nerd-fonts)
