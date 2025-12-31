from google import genai

client = genai.Client(api_key="AIzaSyBfbQBzuAtdt0lPS1xkI9w7-It81VF1T8k")

resp = client.models.generate_content(
    model="gemini-2.5-flash-lite",
    contents="Coffee 120"
)

print(resp.text)
