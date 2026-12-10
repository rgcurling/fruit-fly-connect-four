# Contributing Guidelines

Thanks for your interest in contributing! 🎉

## How to Contribute
1. Fork the repo
2. Create a new branch (`git checkout -b feature/my-feature`)
3. Make changes
4. Commit your work (`git commit -m 'Add new feature'`)
5. Push to your fork and open a Pull Request

## Pull Request Guidelines
- Follow coding style guidelines
- Add/update tests when applicable
- Update documentation if needed
- Before opening a PR, run the checks:
  - backend: `cd backend && pytest && ruff check .`
  - frontend: `cd frontend && npm run lint && npx tsc --noEmit`
- Keep claims about the fly honest: if a number is synthetic or a result is not
  significant, say so (see *Honesty policy* in the README)

## Reporting Issues
Use the [issue tracker](https://github.com/rgcurling/fruit-fly-connect-four/issues) and provide:
- Clear description of the bug
- Steps to reproduce
- Expected behavior
