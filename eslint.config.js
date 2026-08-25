import eslint from '@eslint/js';

export default [
    eslint.configs.recommended,
    {
        files: ['src/simple_scratchpad/web_assets/*.js'],
        languageOptions: {
            ecmaVersion: 'latest',
            sourceType: 'module',
            globals: {
                AbortController: 'readonly',
                Array: 'readonly',
                Error: 'readonly',
                Headers: 'readonly',
                Number: 'readonly',
                Promise: 'readonly',
                String: 'readonly',
                URLSearchParams: 'readonly',
                document: 'readonly',
                fetch: 'readonly',
                structuredClone: 'readonly',
                window: 'readonly',
            },
        },
        rules: {
            eqeqeq: ['error', 'always'],
            'no-eval': 'error',
            'no-implied-eval': 'error',
            'no-new-func': 'error',
            'no-unused-vars': ['error', { argsIgnorePattern: '^_' }],
            'prefer-const': 'error',
        },
    },
];
