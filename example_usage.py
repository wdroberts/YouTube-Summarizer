import asyncio

from src.config import get_config
from src.models.schemas import PipelineRequest
from src.pipelines.full_pipeline import YouTubeIntelligencePipeline


async def main():
    pipeline = YouTubeIntelligencePipeline(get_config())
    result = await pipeline.process(
        PipelineRequest(youtube_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    )
    print(result.title, "\n", result.summary, "\nFiles cleaned:", result.files_cleaned)
    for link in result.research_urls:
        print(f"- [{link.title}]({link.url})")


if __name__ == "__main__":
    asyncio.run(main())
