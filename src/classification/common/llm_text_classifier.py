"""
LLM을 활용한 텍스트 기반 다이어그램 분류기
OCR로 추출된 텍스트를 분석하여 시스템개념도와 시스템구성도를 구분
"""

import os
import json
import logging
from typing import Dict, List, Optional
from pathlib import Path
import argparse

# Ollama 설정
try:
    from langchain_ollama import OllamaLLM
    OLLAMA_AVAILABLE = True
except ImportError:
    OLLAMA_AVAILABLE = False
    print("langchain_ollama 라이브러리가 설치되지 않았습니다. pip install langchain-ollama로 설치하세요.")

# 로깅 설정
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class LLMTextClassifier:
    """Ollama를 활용한 텍스트 기반 다이어그램 분류기"""
    
    def __init__(self, model_name: str = "gemma4:12b"):
        """
        Ollama 텍스트 분류기 초기화
        
        Args:
            model_name: 사용할 Ollama 모델명
        """
        self.model_name = model_name
        
        if not OLLAMA_AVAILABLE:
            raise ImportError("langchain_ollama 라이브러리가 설치되지 않았습니다.")
        
        # LangChain Ollama LLM 초기화 (타임아웃 300초로 설정)
        try:
            self.llm = OllamaLLM(model=model_name, timeout=300)
            logger.info(f"Ollama 텍스트 분류기 초기화 완료 (모델: {model_name})")
        except Exception as e:
            logger.error(f"Ollama 모델 초기화 실패: {e}")
            raise
        
        # Ollama용 분류 프롬프트 템플릿
        self.classification_prompt = """당신은 시스템 아키텍처 전문가입니다. 주어진 텍스트를 분석하여 다음 중 하나로 분류해주세요:

## 핵심 구분 포인트

| 구분 | 시스템 개념도 (Conceptual Diagram) | 시스템 구성도 (Configuration Diagram) |
|------|-----------------------------------|--------------------------------------|
| 관점 | What (무엇을 하는가?) | How (어떻게 구현하는가?) |
| 상세 수준 | 추상적, 단순함 (High-level) | 구체적, 상세함 (Low-level) |
| 포함 정보 | 핵심 기능, 데이터 흐름, 사용자 | 물리적/논리적 서버, DB, S/W 모듈, 네트워크 |
| 주요 대상 | 기획자, 경영진, 고객 (비전문가) | 개발자, 엔지니어, 관리자 (전문가) |
| 목적 | 시스템의 이해 및 공감대 형성 | 시스템의 개발, 구축 및 운영 |

## 분류 기준

**시스템개념도 (Conceptual Diagram)**:
- 비즈니스 프로세스, 사용자 관점, 요구사항 중심
- "사용자", "프로세스", "데이터", "흐름", "요구사항", "기능", "업무", "농부", "재배", "수확" 등
- 높은 수준의 추상화, 비즈니스 로직 중심
- What을 다룸 (무엇을 하는 시스템인가?)

**시스템구성도 (Configuration Diagram)**:
- 기술적 구성요소, 하드웨어, 소프트웨어 중심
- "서버", "데이터베이스", "API", "센서", "IoT", "클라우드", "네트워크", "ESP32", "MQTT", "AWS" 등
- 구체적인 기술 스택, 인프라 중심
- How를 다룸 (어떻게 구현하는가?)
- **중요**: 순서도(flowchart) 형태라도 내용이 기술적 구성요소, 데이터 변환 방법, 프로토콜, 장비 설정 등을 다루면 시스템구성도로 분류
- 데이터 변환 룰, 프로토콜, 오프셋, 변환 방식 등 기술적 세부사항이 포함되면 시스템구성도

분석할 텍스트: {text}

JSON 형식으로 응답:
{{
    "classification": "시스템개념도" 또는 "시스템구성도",
    "confidence": 0.0-1.0,
    "reasoning": "분류 근거 (위 표의 기준에 따라 설명)",
    "key_indicators": ["발견된", "주요", "키워드들"]
}}"""

    def classify_text(self, text: str) -> Dict:
        """
        텍스트를 분석하여 다이어그램 유형 분류
        
        Args:
            text: 분석할 텍스트
            
        Returns:
            분류 결과 딕셔너리
        """
        if not text or text.strip() == "":
            return {
                "classification": "분류불가",
                "confidence": 0.0,
                "reasoning": "텍스트가 비어있음",
                "key_indicators": []
            }
        
        try:
            # 프롬프트 생성
            prompt = self.classification_prompt.format(text=text)
            
            # LangChain Ollama LLM 호출
            response_text = self.llm.invoke(prompt)
            
            # JSON 파싱 시도
            try:
                result = json.loads(response_text)
                return result
            except json.JSONDecodeError:
                # JSON 파싱 실패 시 텍스트에서 정보 추출
                logger.warning("JSON 파싱 실패, 텍스트에서 정보 추출 시도")
                return self._parse_text_response(response_text)
                
        except Exception as e:
            logger.error(f"LLM 분류 실패: {e}")
            return {
                "classification": "분류실패",
                "confidence": 0.0,
                "reasoning": f"LLM 처리 오류: {str(e)}",
                "key_indicators": []
            }
    
    def _parse_text_response(self, response_text: str) -> Dict:
        """
        JSON이 아닌 텍스트 응답을 파싱하여 분류 결과 추출
        
        Args:
            response_text: LLM 응답 텍스트
            
        Returns:
            파싱된 분류 결과
        """
        try:
            # 기본값 설정
            classification = "분류불가"
            confidence = 0.5
            reasoning = "텍스트 파싱으로 추출"
            key_indicators = []
            
            # 분류 결과 추출
            if "시스템개념도" in response_text or "개념도" in response_text:
                classification = "시스템개념도"
            elif "시스템구성도" in response_text or "구성도" in response_text:
                classification = "시스템구성도"
            
            # 신뢰도 추출 (간단한 휴리스틱)
            if "높은" in response_text or "high" in response_text.lower():
                confidence = 0.8
            elif "중간" in response_text or "medium" in response_text.lower():
                confidence = 0.6
            elif "낮은" in response_text or "low" in response_text.lower():
                confidence = 0.4
            
            # 키워드 추출 (간단한 휴리스틱)
            keywords = ["사용자", "프로세스", "데이터", "서버", "데이터베이스", "API", "센서", "IoT"]
            for keyword in keywords:
                if keyword in response_text:
                    key_indicators.append(keyword)
            
            return {
                "classification": classification,
                "confidence": confidence,
                "reasoning": reasoning,
                "key_indicators": key_indicators
            }
            
        except Exception as e:
            logger.error(f"텍스트 파싱 실패: {e}")
            return {
                "classification": "파싱실패",
                "confidence": 0.0,
                "reasoning": f"파싱 오류: {str(e)}",
                "key_indicators": []
            }
    
    def classify_batch(self, texts: List[str]) -> List[Dict]:
        """
        여러 텍스트를 배치로 분류
        
        Args:
            texts: 분석할 텍스트 리스트
            
        Returns:
            분류 결과 리스트
        """
        results = []
        for i, text in enumerate(texts):
            logger.info(f"배치 분류 진행: {i+1}/{len(texts)}")
            result = self.classify_text(text)
            results.append(result)
        return results
    
    def save_results(self, results: List[Dict], output_path: str):
        """
        분류 결과를 JSON 파일로 저장
        
        Args:
            results: 분류 결과 리스트
            output_path: 저장할 파일 경로
        """
        try:
            with open(output_path, 'w', encoding='utf-8') as f:
                json.dump(results, f, ensure_ascii=False, indent=2)
            logger.info(f"분류 결과 저장 완료: {output_path}")
        except Exception as e:
            logger.error(f"결과 저장 실패: {e}")

def main():
    """메인 함수 - 테스트용"""
    parser = argparse.ArgumentParser(description="LLM 기반 다이어그램 분류기")
    parser.add_argument("--model", default="gemma4:12b", help="사용할 Ollama 모델명")
    parser.add_argument("--text", help="분류할 텍스트")
    parser.add_argument("--file", help="분류할 텍스트 파일 경로")
    parser.add_argument("--output", help="결과 저장 파일 경로")
    
    args = parser.parse_args()
    
    # 분류기 초기화
    try:
        classifier = LLMTextClassifier(model_name=args.model)
    except Exception as e:
        print(f"분류기 초기화 실패: {e}")
        return
    
    # 텍스트 입력 처리
    if args.text:
        text = args.text
    elif args.file:
        try:
            with open(args.file, 'r', encoding='utf-8') as f:
                text = f.read()
        except Exception as e:
            print(f"파일 읽기 실패: {e}")
            return
    else:
        text = input("분류할 텍스트를 입력하세요: ")
    
    # 분류 실행
    print(f"텍스트 분류 중... (모델: {args.model})")
    result = classifier.classify_text(text)
    
    # 결과 출력
    print("\n=== 분류 결과 ===")
    print(f"분류: {result['classification']}")
    print(f"신뢰도: {result['confidence']:.3f}")
    print(f"근거: {result['reasoning']}")
    print(f"키워드: {', '.join(result['key_indicators'])}")
    
    # 결과 저장
    if args.output:
        classifier.save_results([result], args.output)

if __name__ == "__main__":
    main()