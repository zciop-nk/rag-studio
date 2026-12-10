# 구조화 CSV 조회 v0.1
원본 리비전의 SHA256을 확인한 후 CSV를 메모리 SQLite에 적재하고 읽기 전용 조회한다. 사용자가 SQL을 직접 넘기지 않는다. 열 이름을 내부 ID로 치환하고 정확 일치 필터 값은 SQL 바인딩한다. count/sum/avg/min/max를 제공하며 수치 연산은 Decimal을 사용한다. 평균은 120자리 정밀도. 유효하지 않은 수치나 비정형 행은 추측하지 않고 오류 처리한다. 최대 5MB/2만 행/100열. 결과에는 원본 리비전 및 매칭된 레코드 번호를 반환한다. 레코드 번호는 기존 CSV 파서와 같은 빈 행 제외 기준이며 물리 줄 번호가 아니다.
현재 제품 API와 검증 테스트만 추가하며, 자연어 SQL 생성·다중 테이블·Builder 노드·UI·평가 연동은 아직 없다. 외부 DB 연결이나 임의 SQL 실행 없음. 실제 데이터 테스트 필요.

공개 자료 검증: Cortez et al. (2009), Wine Quality, UCI Machine Learning Repository, https://doi.org/10.24432/C56S3T (CC BY 4.0). 실제 red CSV 1599행을 제품에 업로드하여 16개 집계 요청의 결과와 레코드 번호를 독립 csv.DictReader/Decimal 결과와 비교한다. 원본 SHA256을 출력한다. CI 완료 전 성공을 주장하지 않는다.
