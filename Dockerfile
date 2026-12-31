FROM mcr.microsoft.com/dotnet/sdk:9.0

WORKDIR /task

COPY . /task

RUN mkdir -p /tmp/empty-nuget \
    && dotnet restore workspace/KnowTree.sln --source /tmp/empty-nuget \
    && dotnet build workspace/KnowTree.sln -c Release --no-restore

# The verifier needs Python 3 and a Chrome/Chromium binary on the PATH.
RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 chromium \
    && rm -rf /var/lib/apt/lists/*

ENV CHROME_BIN=/usr/bin/chromium

# Default: verify the baseline (expected to fail until the task is solved).
CMD ["bash", "verifier/run_verifier.sh", "workspace"]