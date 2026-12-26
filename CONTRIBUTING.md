# Contributing to Drone Dashboard System

First off, thank you for considering contributing to this project! This system was built to improve flight safety, and your contributions help that mission.

## How Can I Contribute?

### Reporting Bugs

Before creating bug reports, please check existing issues. When creating a bug report, include:

- **Clear title** describing the issue
- **Steps to reproduce** the problem
- **Expected behavior** vs what actually happened
- **Screenshots** if applicable
- **System information:**
  - Raspberry Pi model
  - OS version (`cat /etc/os-release`)
  - Python version (`python3 --version`)

### Suggesting Enhancements

Enhancement suggestions are welcome! Please include:

- **Clear description** of the feature
- **Use case** - why is this needed?
- **Proposed solution** if you have one
- **Alternatives considered**

### Pull Requests

1. **Fork the repo** and create your branch from `main`
2. **Make your changes:**
   - Follow existing code style
   - Add comments for complex logic
   - Update documentation as needed
3. **Test thoroughly:**
   - Test on actual Raspberry Pi hardware
   - Verify all three dashboards work
   - Check auto-start functionality
4. **Update CHANGELOG.md** with your changes
5. **Submit the pull request** with clear description

## Development Setup

```bash
# Clone your fork
git clone https://github.com/your-username/drone-dashboard-system.git
cd drone-dashboard-system

# Create a branch
git checkout -b feature/my-feature

# Make changes and test
# ... your work here ...

# Commit with clear message
git commit -m "Add: description of feature"

# Push and create PR
git push origin feature/my-feature
```

## Code Style

### Python
- Follow PEP 8 guidelines
- Use meaningful variable names
- Add docstrings for functions
- Handle exceptions appropriately

### HTML/JavaScript
- Use consistent indentation (2 spaces)
- Add comments for complex logic
- Keep JavaScript in `<script>` tags unless file is large
- Use modern ES6+ syntax

### Shell Scripts
- Use `#!/bin/bash` shebang
- Add comments explaining what sections do
- Use meaningful variable names in CAPS
- Include error handling (`set -e`)

## Testing

For the wall in `ops/`:

1. Run `python3 -m unittest discover -s tests` from `ops/`
2. Open the wall at 1920x1080 and the editor on a phone
3. Add, edit and delete a flight
4. On a Pi: install, reboot and confirm the screen starts by itself

Any change to verdict logic needs a test showing that missing or old data does not give GO.

## Documentation

If you add features, please update:

- README.md - Main documentation
- CHANGELOG.md - Version history
- Relevant docs/ files
- Code comments

## Commit Message Guidelines

Use clear, descriptive commit messages:

```
Add: Feature X to improve Y
Fix: Issue with Z not working
Update: Documentation for feature X
Refactor: Simplify code in module Y
```

## License

By contributing, you agree that your contributions will be licensed under the MIT License.

## Questions?

Feel free to open an issue with the `question` label or start a discussion on GitHub Discussions.

## Code of Conduct

### Our Standards

- Be respectful and inclusive
- Welcome newcomers
- Focus on what's best for the community
- Show empathy towards others

### Unacceptable Behavior

- Harassment or discriminatory language
- Trolling or insulting comments
- Public or private harassment
- Publishing others' private information

## Recognition

Contributors will be recognized in:
- CHANGELOG.md for each release
- README.md acknowledgments section
- GitHub contributors page

Thank you for helping make drone operations safer! 🚁
