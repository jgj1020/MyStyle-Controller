# MyStyle Controller

공개 표준 Ubuntu runner에서 5분마다 `parksunsu0113/MyStyle`의 원격 SHA를 조회한다. 원본의 허용 branch는 **장경준선배**이며 main·팀원 branch는 Git 객체로만 읽는다. 팀원 코드·설치 스크립트는 실행하지 않는다.

현재 게시 gate는 **OFF**다. 원본 소유자 정책 확인과 `MYSTYLE_DISPATCH_TOKEN` Secret 연결 전에는 읽기 검사·영구 이력만 운영한다. 정책 조회 HTTP 403을 별도 인증으로 우회하지 않는다. 사용 중인 PC 로그인 토큰을 복사하지 않는다.

- [`controller` branch](https://github.com/jgj1020/MyStyle-Controller/tree/controller): 검토된 clock·운영 코드. cron `*/5 * * * *`는 목표 주기이며 GitHub 지연·누락 가능성이 있다.
- [`history` branch](https://github.com/jgj1020/MyStyle-Controller/tree/history): hash chain의 불변 사건·checkpoint와 최신 health. artifact 만료에 의존하지 않는다. 아직 실제 run 전에는 branch가 없을 수 있다.
- 변경된 branch는 기존 증분 엔진으로 검사한다. KST 09시·18시는 전체 정적 검사하며 지연된 슬롯은 다음 tick에서 현재 스냅샷으로 복구한다.
- 원본 실행 코드는 scripts/tests/.github Git tree를 고정해 검토되지 않은 자동화 코드가 실행되는 것을 막는다.
- 변경 없는 poll은 원본 문서·Controller 이력 커밋을 만들지 않는다. 실제 전체 검사·실패·회복·게시 결과는 Git 이력에 남긴다.
- artifact/cache·유료 runner·외부 유료 서비스를 사용하지 않는다. 공개 표준 runner만 허용하며 private 전환 시 job을 할당하지 않는다. Git 저장소 자체의 서비스 제한과 GitHub 전체 장애는 별도 한계다.

## 중지

1. 즉시 다음 job 중지: repository variable `MYSTYLE_CONTROLLER_ENABLED=false`.
2. 진행 중 작업도 다음 안전 경계에서 중지: `control.json`의 `enabled=false`.
3. 게시만 중지: `MYSTYLE_PUBLISH_ENABLED=false` 및 `control.json.publish_enabled=false`.
4. GitHub Actions UI에서 실행 중 run 취소 또는 workflow Disable도 가능하다.

게시 허용은 `control.json`의 enabled/publish_enabled/owner_policy_confirmed와 repository variable, Secret이 모두 필요하다. 실행 중 live policy를 다시 확인한다. 원본 publisher의 config/source SHA/경로/ref 검증은 별도로 유지한다. Controller token은 Controller history만 쓰며 원본을 push하지 않는다.

## Secret·정책 연결

Secret 값은 채팅·로그·파일에 넣지 않는다. [Controller Actions Secrets](https://github.com/jgj1020/MyStyle-Controller/settings/secrets/actions)에 직접 등록한다.

- `MYSTYLE_DISPATCH_TOKEN`: 원본 MyStyle의 Actions:write·Metadata:read 권한. 소유자 발급 인증 또는 원본에 설치한 GitHub App의 인증 권장. 외부 협업자의 fine-grained PAT에는 제약이 있다. 개인 PC의 광범위한 OAuth token을 복사하지 않는다.
- `MYSTYLE_ALERT_WEBHOOK` (선택): Slack 또는 Discord 알림 URL. 연결 시 HTTP 수신 응답까지 검증하되 실제 사용자 수신은 별도 확인한다.
- 원본 소유자가 장경준선배 관리 문서의 상시 게시 및 원본 Actions contents:write 정책을 허용했는지 확인해야 한다. 정책 확인 전에는 publish gate를 켜지 않는다.

## 검증 상태

로컬 Controller 회귀 테스트 16개와 workflow actionlint 검증을 진행했다. 기존 원본 98개는 변경하지 않으며, 신뢰된 소스 tree가 바뀐 첫 실행에서 다시 검증한다. 실제 scheduled event, 게시 commit, checkpoint 복구, 실패 알림 수신, 중지 시험의 결과는 실제 run URL과 `history`에 기록한 후에만 완료로 판정한다.

GitHub Actions 실패 상태·error annotation은 항상 발생한다. 이메일/웹 수신은 [개인 Actions 알림 설정](https://github.com/settings/notifications)의 선택에 달려 있으므로 알림 수신을 자동 완료 처리하지 않는다. GitHub 자체 장애나 schedule 중단은 같은 플랫폼 내부 감시만으로 완전히 탐지할 수 없다.

원본의 기존 98개는 그대로 유지되며 신규 6개를 포함한 104개가 통과했다. 원본 소유자는 `MYSTYLE_OWNER_POLICY_CONFIRMED=true` variable 설정이 필요하다. Controller는 등록된 control-center workflow의 controller_mode를 호출하고 원본의 artifact-free reusable job이 관리 문서만 게시한다. App 방식은 MYSTYLE_APP_ID·MYSTYLE_APP_PRIVATE_KEY Secrets로 실행마다 단기 Actions token을 생성한다. 현재 소유자·Secret 연결은 미확인이라 게시 OFF다.
