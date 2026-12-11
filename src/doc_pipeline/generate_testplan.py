import os
import sys
import time
from datetime import datetime
from pathlib import Path
from langchain_ollama import OllamaLLM
from langchain_core.prompts import PromptTemplate

_code_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_code_root / "core"))
from code_paths import setup_project_paths

setup_project_paths()

# 공통 모듈 import
try:
    from config_models import get_ollama_model
    CONFIG_AVAILABLE = True
except ImportError:
    print("⚠️ config_models를 찾을 수 없습니다. 기본 매핑을 사용합니다.")
    CONFIG_AVAILABLE = False
    
    def get_ollama_model(model_key, default='qwen3.5:9b'):
        model_map = {
            'gemma': 'gemma4:12b',
            'qwen': 'qwen3.5:9b',
            'llama': 'llama3.2-vision',
            'ministral': 'ministral-3:14b'
        }
        return model_map.get(model_key, default)


def _stem_without_adr_suffix(stem: str) -> str:
    """ADR 파일명 stem에서 끝 _ADR 제거. 대소문자 혼용(_adr)도 처리."""
    if len(stem) >= 4 and stem[-4:].upper() == "_ADR":
        return stem[:-4]
    return stem


def _llm_invoke_to_str(result):
    """OllamaLLM.invoke()가 str 또는 AIMessage 등으로 올 수 있어 문자열로 통일."""
    if result is None:
        return ""
    if isinstance(result, str):
        return result
    if hasattr(result, "content"):
        c = getattr(result, "content", None)
        if isinstance(c, str):
            return c
        if c is not None:
            return str(c)
    return str(result)


class TestPlanGenerator:
    """
    RAG 시스템의 분석 결과를 바탕으로 Test Plan을 생성하는 클래스입니다.
    """
    def __init__(self, llm_model="qwen"):
        print("Test Plan 생성기 초기화 중...")
        self.llm_model = llm_model
        
        # LLM 모델 동적 선택 (config_models 사용)
        model_name = get_ollama_model(llm_model, 'qwen3.5:9b')
        print(f"선택된 LLM: {model_name}")
        self.llm = OllamaLLM(model=model_name, timeout=300, temperature=0)
        self.llm_display_name = llm_model
        
        # Test Plan 생성을 위한 프롬프트 템플릿에 날짜 변수 추가
        self.prompt_template = """
당신은 숙련된 QA(Test) 전문가입니다. 아래 시스템 분석 내용을 기반으로 스마트팜 통합 관리 시스템에 대한 **실무 수준의 Test Plan**을 작성하세요.  

오늘 날짜는 {today_date}입니다. 이 날짜를 Test Plan의 '작성일'로 사용해 주세요.

Test Plan에는 다음 항목들을 반드시 포함하세요:

1. **테스트 개요**
   - 목적
   - 범위
   - 테스트 전략 (자동화/수동 비율, 테스트 피라미드, 리스크 기반 테스트 포함)

2. **테스트 목표**
   - 정량적 KPI 포함
   - 성공 기준 명시

3. **테스트 범위**
   - 기능별 / 비기능별 / UX/UI별 항목과 설명
   - 우선순위 정의 (High, Medium, Low) 및 기준 설명

4. **테스트 접근 방법**
   - 기능 테스트, 통합 테스트, 성능 테스트, 보안 테스트, UX/UI 테스트, 회귀 테스트
   - 각 테스트 항목별 목적, 방법, 우선순위, 자동화/수동 여부, 사용 도구 포함

5. **테스트 케이스 예시**
   - 1~2개 핵심 테스트 케이스 작성 (ID, 시나리오, 입력 데이터, 예상 결과 포함)
   - 요구사항과 매핑

6. **테스트 환경**
   - 서버/클라이언트 환경
   - DB, 센서 시뮬레이터 등
   - 테스트 도구 및 자동화 도구
   - 운영 환경 대비 QA 환경 차이 설명

7. **테스트 일정**
   - 단계별 기간, 주요 활동, 투입 인력, 리소스
   - UX/UI 테스트 및 리뷰 단계 포함

8. **테스트 기준**
   - 합격 기준, 불합격 기준
   - KPI 달성 여부와 테스트 통과율 기준 명시

9. **리스크 및 대응 방안**
   - 표 형태로 작성: 위험, 발생 가능성, 영향도, 대응 계획, 우선순위
   - 데이터 손실, 환경 의존성, 보안 취약점 등 포함

10. **승인**
    - 문서 승인자, 직책, 서명, 날짜 포함
    - 리뷰/피드백 단계와 최종 승인 기준 명시

분석 내용:
{analysis_text_from_file}

Test Plan:
"""




        
        self.prompt = PromptTemplate(
            template=self.prompt_template,
            input_variables=["analysis_text_from_file", "today_date"]
        )
        print("Test Plan 생성기 초기화 완료")

    def generate_test_plan(self, analysis_file_path, save_result_file=True):
        """
        주어진 분석 파일로부터 Test Plan을 생성하고 파일로 저장합니다.
        
        Args:
            analysis_file_path (str): 분석 텍스트 파일의 경로.
            save_result_file (bool): False이면 LLM 결과만 반환하고 디스크에 저장하지 않음.
        """
        print(f"\n분석 파일 처리 시작: {os.path.basename(analysis_file_path)}")
        
        # 분석 파일 내용 읽기
        try:
            with open(analysis_file_path, 'r', encoding='utf-8') as f:
                analysis_text = f.read()
        except FileNotFoundError:
            print(f"오류: {analysis_file_path} 파일을 찾을 수 없습니다.")
            return "파일을 읽을 수 없습니다."
        except Exception as e:
            print(f"파일 읽기 실패: {str(e)}")
            return "파일을 읽을 수 없습니다."

        # 현재 날짜 가져오기
        today_date = datetime.now().strftime("%Y년 %m월 %d일")

        # LLM 처리 시작 시간 측정
        llm_start_time = time.time()
        
        try:
            # 프롬프트 생성
            formatted_prompt = self.prompt.format(analysis_text_from_file=analysis_text, today_date=today_date)
            
            # LLM 호출
            print("Test Plan 생성 중... (최대 5분 소요)")
            result = _llm_invoke_to_str(self.llm.invoke(formatted_prompt))
            
            # LLM 처리 시간 측정 완료
            llm_time = time.time() - llm_start_time
            print("Test Plan 생성 완료")
            print(f"LLM 처리 시간: {llm_time:.2f}초")
            
            if save_result_file:
                try:
                    # 결과 저장할 폴더 생성
                    result_dir = os.path.dirname(os.path.abspath(analysis_file_path))
                    if not result_dir:  # 상대 경로인 경우 현재 디렉토리 사용
                        result_dir = os.getcwd()
                    os.makedirs(result_dir, exist_ok=True)
                    
                    original_filename = os.path.splitext(os.path.basename(analysis_file_path))[0]
                    original_filename = _stem_without_adr_suffix(original_filename)
                    result_file = os.path.join(result_dir, f"{original_filename}_TestPlan.md")
                    
                    with open(result_file, 'w', encoding='utf-8') as f:
                        f.write(f"Test Plan 생성 결과 (LLM: {self.llm_display_name})\n")
                        f.write("="*50 + "\n\n")
                        f.write(result)
                    
                    print(f"\nTest Plan이 {result_file}에 성공적으로 저장되었습니다.")
                except Exception as e:
                    print(f"결과 저장 중 오류 발생: {str(e)}")
            
            return result
        except Exception as e:
            print(f"Test Plan 생성 중 오류 발생: {str(e)}")
            return "Test Plan 생성 중 오류가 발생했습니다."

def main():
    print("---------------------------------------")
    print("Test Plan 생성기")
    print("---------------------------------------")

    # 사용자로부터 입력 파일 경로 받기
    analysis_file_path = input("분석 텍스트 파일(.txt)의 전체 경로를 입력하세요: ").strip()
    
    if not os.path.exists(analysis_file_path):
        print("오류: 입력된 파일 경로가 존재하지 않습니다. 프로그램을 종료합니다.")
        return

    # 사용자로부터 LLM 모델 선택 받기
    llm_choices = ['gemma', 'qwen', 'llama']
    print("\nTest Plan 생성을 위해 사용할 LLM 모델을 선택하세요:")
    for i, model in enumerate(llm_choices, 1):
        print(f"{i}. {model}")
        
    while True:
        try:
            choice = int(input("선택 (번호 입력): ").strip())
            if 1 <= choice <= len(llm_choices):
                selected_llm = llm_choices[choice - 1]
                break
            else:
                print("유효하지 않은 번호입니다. 다시 입력해 주세요.")
        except ValueError:
            print("숫자를 입력해 주세요.")
            
    # Test Plan 생성기 실행
    test_plan_generator = TestPlanGenerator(llm_model=selected_llm)
    test_plan_generator.generate_test_plan(analysis_file_path)

if __name__ == "__main__":
    main()
