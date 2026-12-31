#!/usr/bin/env bash
# Shared by chezmoi and dotfiles-doctor. Only an explicit --apply can write.
set -euo pipefail

if [[ $# != 1 || ( $1 != --check && $1 != --apply ) ]]; then
  echo "Usage: bash macos-settings.sh --check|--apply" >&2
  exit 2
fi
mode=$1
drift=0
dock_changed=false
finder_changed=false

preference() {
  local domain=$1 key=$2 type=$3 value=$4 expected=$4 current
  if [[ $type == -bool ]]; then
    if [[ $value == true ]]; then expected=1; else expected=0; fi
  fi
  if current=$(defaults read "$domain" "$key" 2>/dev/null) && [[ $current == "$expected" ]]; then
    return
  fi
  if [[ $mode == --check ]]; then
    echo "$domain $key: expected $value"
    drift=1
    return
  fi
  defaults write "$domain" "$key" "$type" "$value"
  if [[ $(defaults read "$domain" "$key") != "$expected" ]]; then
    echo "Could not verify $domain $key" >&2
    exit 1
  fi
  if [[ $domain == com.apple.dock ]]; then dock_changed=true; fi
  if [[ $domain == com.apple.finder || $key == AppleShowAllExtensions ]]; then finder_changed=true; fi
}

preference NSGlobalDomain KeyRepeat -int 2
preference NSGlobalDomain InitialKeyRepeat -int 15
preference NSGlobalDomain ApplePressAndHoldEnabled -bool false
preference NSGlobalDomain NSAutomaticSpellingCorrectionEnabled -bool false
preference NSGlobalDomain NSAutomaticQuoteSubstitutionEnabled -bool false
preference NSGlobalDomain NSAutomaticDashSubstitutionEnabled -bool false
preference NSGlobalDomain AppleShowAllExtensions -bool true
preference com.apple.finder ShowPathbar -bool true
preference com.apple.finder FXPreferredViewStyle -string Nlsv
preference com.apple.dock autohide -bool false
preference com.apple.dock tilesize -int 16
preference com.apple.dock show-recents -bool false
if [[ $dock_changed == true ]]; then killall Dock 2>/dev/null || true; fi
if [[ $finder_changed == true ]]; then
  echo "Relaunch Finder after any file transfers finish to see the new settings."
fi
exit "$drift"
