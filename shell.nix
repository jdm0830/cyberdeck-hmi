{ pkgs ? import <nixpkgs> {} }:

pkgs.mkShell {
  buildInputs = with pkgs; [
    python312
    python312Packages.pip
    python312Packages.virtualenv
    git
    # Optional: docker and docker-compose for the preferred workflow
    docker
    docker-compose
  ];

  shellHook = ''
    echo "CyberDeckOS Nix Shell"
    echo "  Recommended: docker compose run --rm dev"
    echo "  Native:      python -m venv .venv && source .venv/bin/activate && pip install -e '.[dev]'"
  '';
}
