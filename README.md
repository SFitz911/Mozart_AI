# 🎼 Mozart AI - Dual AI Code Review System

**Mozart AI** is a sophisticated code review system that uses multiple AI reviewers to provide comprehensive, unbiased code analysis. Get feedback from different AI perspectives and let an AI judge consolidate the results into actionable insights.

## 🚀 Why Mozart AI?

- **🎭 Multiple Perspectives**: Two different AI reviewers analyze your code independently
- **⚖️ AI Judge**: Consolidates reviews and resolves conflicts for final assessment  
- **🔍 Comprehensive Analysis**: Covers correctness, security, performance, clarity, and maintainability
- **⚡ Fast & Full Modes**: Quick single-reviewer feedback or comprehensive dual analysis
- **🔧 Easy Setup**: Simple configuration with automatic discovery
- **🌐 Multi-Provider**: Supports OpenAI, DeepSeek, Anthropic, and custom APIs

## ⭐ Key Features

✅ **Dual AI Review System** - Two reviewers + judge for balanced feedback  
✅ **Python API** - Easy integration into existing projects  
✅ **File & Code Review** - Analyze files or code snippets  
✅ **Detailed Scoring** - 5-category scoring with specific recommendations  
✅ **Test Suggestions** - AI-generated test case recommendations  
✅ **Flexible Configuration** - Multiple ways to configure reviewers

## 🎯 Quick Start (5 Minutes)

### 1. Get the Code
```bash
git clone https://github.com/SFitz911/Mozart_AI.git
cd Mozart_AI
pip install -r requirements.txt
```

### 2. Get Your API Keys (Choose One or Both)
- **OpenAI**: Go to https://platform.openai.com/api-keys → Create new key
- **DeepSeek**: Go to https://platform.deepseek.com/api-keys → Create new key

### 3. Create Configuration
Copy the example config and add your API keys:
```bash
copy .env.mozart.example .env.mozart
```

Edit `.env.mozart` and add your API keys:
```env
# Replace with your actual API keys
openai_api_key=sk-your-openai-key-here
deepseek_api_key=your-deepseek-key-here
```

### 4. Test It Out!
```python
from mozart import Mozart

# Initialize Mozart
mozart = Mozart()

# Review some code
code = """
def divide(a, b):
    return a / b
"""

result = mozart.review(code)
print(f"Grade: {result['grade']}")
print(f"Summary: {result['summary']}")
```

**That's it!** 🎉 You're now running dual AI code reviews!

## 💡 Usage Examples

### Basic Code Review
```python
from mozart import Mozart

mozart = Mozart()

# Review a function
code = """
def fibonacci(n):
    if n <= 1:
        return n
    return fibonacci(n-1) + fibonacci(n-2)
"""

result = mozart.review(code, mode="full")  # or "fast"
print(f"🎯 Grade: {result['grade']}")
print(f"📝 Summary: {result['summary']}")

# Check individual scores
for category, score in result['total_scores'].items():
    print(f"   {category.title()}: {score}/10")
```

### Review a File
```python
# Review any Python file
result = mozart.review_file("my_script.py")

if result['issues']:
    print("🔍 Issues found:")
    for issue in result['issues']:
        print(f"   - {issue['description']}")

if result['improvements']:
    print("💡 Suggestions:")
    for improvement in result['improvements']:
        print(f"   - {improvement['suggestion']}")
```

### Compare Reviewers
```python
result = mozart.review(code, mode="full")

print(f"🥇 Winner: {result['winner']}")
print(f"📊 Reviewer A ({result['reviewer_a_name']}): Grade {result['reviewer_a']['grade']}")
print(f"📊 Reviewer B ({result['reviewer_b_name']}): Grade {result['reviewer_b']['grade']}")
print(f"⚖️ Judge Final Decision: {result['grade']}")
```

### Quick Test Run
Try this immediately after setup:
```bash
cd Mozart_AI
python examples/basic_usage.py
```

## ⚙️ Configuration Options

Mozart automatically finds `.env.mozart` in your project directory. Here are the key settings:

### Essential Settings
```env
# Reviewer A (Primary)
reviewer_a_provider=openai
reviewer_a_model=gpt-4
openai_api_key=your_key_here

# Reviewer B (Secondary) 
reviewer_b_provider=deepseek
reviewer_b_model=deepseek-chat
deepseek_api_key=your_key_here

# Judge (Final Decision)
judge_provider=openai
judge_model=gpt-4
```

### Supported Providers
| Provider | Models | Get API Key |
|----------|---------|-------------|
| **OpenAI** | gpt-4, gpt-3.5-turbo | https://platform.openai.com/api-keys |
| **DeepSeek** | deepseek-chat | https://platform.deepseek.com/api-keys |
| **Anthropic** | claude-3-sonnet, claude-2 | https://console.anthropic.com/ |

### Advanced Options
```env
# Custom names for reviewers
reviewer_a_name=My Custom Reviewer A
reviewer_b_name=My Custom Reviewer B

# Timeout for API calls
timeout=30

# Agent identification
agent_name=Mozart AI
```

## 🔧 Troubleshooting

### "No API key configured"
- Make sure your `.env.mozart` file exists
- Check that API keys don't have extra spaces or quotes
- Verify the provider name matches exactly (openai, deepseek, anthropic)

### "Connection failed"
- Check your internet connection
- Verify API keys are valid and have credits
- Some providers may have rate limits

### Import errors
```bash
# Make sure you're in the Mozart_AI directory
cd Mozart_AI
python -c "import mozart; print('✅ Working!')"
```

### Still having issues?
1. Try the example: `python examples/basic_usage.py`
2. Check the example config: `.env.mozart.example`
3. Create an issue on GitHub: https://github.com/SFitz911/Mozart_AI/issues

## 🛣️ What's Next?

Mozart AI is ready to use right now, but here's what's coming:

### ✅ Available Now
- ✅ **Python API** - Full functionality ready
- ✅ **Dual AI Reviews** - OpenAI + DeepSeek working
- ✅ **File Review** - Analyze any code file
- ✅ **Judge System** - Consolidated final decisions
- ✅ **Easy Config** - Auto-discovery of .env.mozart

### 🚧 Coming Soon
- 🔄 **GUI Interface** - User-friendly desktop app
- 📱 **CLI Tool** - Command-line batch processing  
- 🧪 **Test Suite** - Comprehensive testing
- 📚 **More Examples** - Advanced usage patterns
- 🌐 **More AI Providers** - Additional model support

### 💡 Ideas for Enhancement
- Web interface for team collaboration
- IDE integration (VS Code extension)
- Code diff analysis
- Review templates and presets
- Team review workflows

---

## 📞 Support & Contributing

- 🐛 **Issues**: [GitHub Issues](https://github.com/SFitz911/Mozart_AI/issues)
- 💬 **Discussions**: [GitHub Discussions](https://github.com/SFitz911/Mozart_AI/discussions)
- 🔧 **Contributing**: Fork → Feature Branch → Pull Request
- ⭐ **Star the repo** if you find it useful!

---

**🎼 Mozart AI - Where Multiple AI Minds Make Better Code** 

*Developed by Sean Fitz | MIT License | 2025*