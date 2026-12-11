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
    """OllamaLLM.invoke()가 str 또는 AIMessage 등으로 올 수 있어 배치/앱에서 안전히 문자열로 통일."""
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


class PRDGenerator:
    """
    RAG 시스템의 분석 결과를 바탕으로 PRD(제품 요구 사항 문서)를 생성하는 클래스입니다.
    """
    def __init__(self, llm_model="qwen"):
        print("PRD 생성기 초기화 중...")
        self.llm_model = llm_model
        
        # LLM 모델 동적 선택 (config_models 사용)
        model_name = get_ollama_model(llm_model, 'qwen3.5:9b')
        print(f"선택된 LLM: {model_name}")
        self.llm = OllamaLLM(model=model_name, timeout=300, temperature=0)
        self.llm_display_name = llm_model
        
        # PRD 생성을 위한 프롬프트 템플릿에 날짜 변수 추가
        self.prompt_template = """
당신은 숙련된 제품 관리자입니다. 주어진 시스템 분석 내용을 바탕으로 포괄적이고 실무에 적합한 PRD(제품 요구 사항 문서)를 작성해야 합니다.

오늘 날짜는 {today_date}입니다. 이 날짜를 PRD의 '작성일'로 사용해 주세요.

PRD는 다음 섹션들로 구성해 주세요:

1. **문서 정보**
   - 프로젝트명
   - 버전 (초안이면 v0.1 등으로 명시)
   - 작성일: {today_date}
   - 작성자/팀

2. **프로젝트 개요**
   - 프로젝트의 목표와 필요성
   - 기대 효과를 3개의 bullet point로 요약

3. **주요 기능**
   - 기능을 표로 정리 (기능명 / 목적 / 사용자 가치)

4. **시스템 아키텍처 개요**
   - 전체 아키텍처를 간단한 텍스트 다이어그램으로 표현
   - 구성 요소별 역할 설명
   - 기술 스택 및 선택 근거(예: Kafka를 사용한 이유, 캐시 계층 필요성 등)

5. **잠재적 위험 및 대응 방안**
   - 표 형식으로 정리 (위험 요소 / 영향 / 대응 방안 / 우선순위[High/Medium/Low])

6. **로드맵**
   - 단계별 일정 (단계 / 기간 / 주요 마일스톤 / 책임 부서)

7. **성공 지표 (KPI)**
   - 정량적 지표 (예: 처리 속도, 가용성, 데이터 정합성 등)
   - 정성적 지표 (예: 사용자 만족도, 활용도 등)

분석 내용:
{analysis_text_from_file}

PRD:
"""
        
        self.prompt = PromptTemplate(
            template=self.prompt_template,
            input_variables=["analysis_text_from_file", "today_date"]
        )
        print("PRD 생성기 초기화 완료")

    def generate_prd(self, analysis_file_path, save_result_file=True):
        """
        주어진 분석 파일로부터 PRD를 생성하고 파일로 저장합니다.
        
        Args:
            analysis_file_path (str): 분석 텍스트 파일의 경로.
            save_result_file (bool): False이면 LLM 결과만 반환하고 디스크에 저장하지 않음
                (호출 측에서 단일 형식으로 저장할 때 중복 파일 방지용).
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
            print("PRD 생성 중... (최대 5분 소요)")
            result = _llm_invoke_to_str(self.llm.invoke(formatted_prompt))
            
            # LLM 처리 시간 측정 완료
            llm_time = time.time() - llm_start_time
            print("PRD 생성 완료")
            print(f"LLM 처리 시간: {llm_time:.2f}초")
            
            # 결과를 txt 파일로 저장 (CLI 단독 실행 시에만 기본 저장)
            if save_result_file:
                try:
                    # 결과 저장할 폴더 생성
                    result_dir = os.path.dirname(os.path.abspath(analysis_file_path))
                    if not result_dir:  # 상대 경로인 경우 현재 디렉토리 사용
                        result_dir = os.getcwd()
                    os.makedirs(result_dir, exist_ok=True)
                    
                    # 원본 파일명을 기반으로 결과 파일명 생성 (잘못된 *_ADR_PRD.md 중복 방지)
                    original_filename = os.path.splitext(os.path.basename(analysis_file_path))[0]
                    original_filename = _stem_without_adr_suffix(original_filename)
                    result_file = os.path.join(result_dir, f"{original_filename}_PRD.md")
                    
                    with open(result_file, 'w', encoding='utf-8') as f:
                        f.write(f"PRD 생성 결과 (LLM: {self.llm_display_name})\n")
                        f.write("="*50 + "\n\n")
                        f.write(result)
                    
                    print(f"\nPRD가 {result_file}에 성공적으로 저장되었습니다.")
                except Exception as e:
                    print(f"결과 저장 중 오류 발생: {str(e)}")
            
            return result
        except Exception as e:
            print(f"PRD 생성 중 오류 발생: {str(e)}")
            return "PRD 생성 중 오류가 발생했습니다."

def main():
    print("---------------------------------------")
    print("PRD(제품 요구 사항 문서) 생성기")
    print("---------------------------------------")

    # 사용자로부터 입력 파일 경로 받기
    analysis_file_path = input("분석 텍스트 파일(.txt)의 전체 경로를 입력하세요: ").strip()
    
    if not os.path.exists(analysis_file_path):
        print("오류: 입력된 파일 경로가 존재하지 않습니다. 프로그램을 종료합니다.")
        return

    # 사용자로부터 LLM 모델 선택 받기
    llm_choices = ['gemma', 'qwen', 'llama']
    print("\nPRD 생성을 위해 사용할 LLM 모델을 선택하세요:")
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
            
    # PRD 생성기 실행
    prd_generator = PRDGenerator(llm_model=selected_llm)
    prd_generator.generate_prd(analysis_file_path)

if __name__ == "__main__":
    main()
