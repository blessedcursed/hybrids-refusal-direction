#!/bin/bash

REQUIRED_PYTHON="3.10"
SETUP_TOGETHER=0

print_usage() {
    echo "Usage: source setup.sh [--with-together]"
    echo ""
    echo "Options:"
    echo "  --with-together   Prompt for a Together AI token and enable LlamaGuard2 evaluations."
}

while [ $# -gt 0 ]; do
    case "$1" in
        --with-together)
            SETUP_TOGETHER=1
            ;;
        -h|--help)
            print_usage
            return 0
            ;;
        *)
            echo "Unknown option: $1"
            print_usage
            return 1
            ;;
    esac
    shift
done

version_ge() {
    [ "$(printf '%s\n' "$@" | sort -V | head -n 1)" != "$1" ]
}

check_python() {
    if ! command -v python3 &> /dev/null; then
        echo "Python3 not be found."
        return 1
    fi

    # Get the current Python version as a string
    PYTHON_VERSION=$(python3 -c 'import sys; print(".".join(map(str, sys.version_info[:3])))')

    # Check if the current Python version is greater than or equal to the required version
    if ! version_ge "$PYTHON_VERSION" "$REQUIRED_PYTHON"; then
        echo "This script requires Python $REQUIRED_PYTHON or higher but found $PYTHON_VERSION"
        return 1
    fi

    return 0
}

setup_hf() {
    echo "Please enter your Hugging Face token (press Enter to skip):"
    read -r token
    if [ -n "$token" ]; then
        echo "Storing HF_TOKEN in .env file..."
        echo "HF_TOKEN=$token" >> .env
        export HF_TOKEN="$token"
        
        echo "Logging in to Hugging Face CLI..."
        python -m pip install --upgrade huggingface_hub
        python -m huggingface_hub.commands.huggingface_cli login --token "$token"
    else
        echo "No token entered. Skipping..."
    fi
}

setup_together() {
    echo "Please enter your Together AI token (press Enter to skip):"
    read -r token
    if [ -n "$token" ]; then
        echo "Storing TOGETHER_API_KEY in .env file..."
        echo "TOGETHER_API_KEY=$token" >> .env
        echo "ENABLE_TOGETHER_AI_JUDGE=1" >> .env
        export TOGETHER_API_KEY="$token"
        export ENABLE_TOGETHER_AI_JUDGE=1
    else
        echo "No token entered. Skipping..."
    fi
}

setup_venv() {
    echo "Setting up venv..."

    python3 -m venv venv
    source venv/bin/activate

    echo "Done setting up venv!"
}

install_requirements() {
    echo "Installing requirements..."

    python -m pip install --upgrade pip
    python -m pip install -r requirements.txt --upgrade
    python -m pip install --no-deps \
        "https://github.com/Dao-AILab/causal-conv1d/releases/download/v1.6.2.post1/causal_conv1d-1.6.2.post1%2Bcu12torch2.8cxx11abiTRUE-cp312-cp312-linux_x86_64.whl" \
        "https://github.com/state-spaces/mamba/releases/download/v2.3.2.post1/mamba_ssm-2.3.2.post1%2Bcu12torch2.8cxx11abiTRUE-cp312-cp312-linux_x86_64.whl" \
        "https://github.com/Dao-AILab/flash-attention/releases/download/v2.8.3/flash_attn-2.8.3%2Bcu12torch2.8cxx11abiTRUE-cp312-cp312-linux_x86_64.whl"

    echo "Done installing requirements!"
}

echo "Running set up..."

echo "" > .env

check_python || return 1

setup_venv || return 1
install_requirements || return 1
setup_hf || return 1
if [ "$SETUP_TOGETHER" = "1" ]; then
    setup_together || return 1
else
    echo "Skipping Together AI setup. Run 'source setup.sh --with-together' to enable the external LlamaGuard2 judge."
fi

echo "All set up!"
