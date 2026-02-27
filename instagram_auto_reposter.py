"""
Instagram Video Auto Cross-Poster - AUTOMATED VERSION
Downloads latest video from source and auto-posts to target account
"""

import instaloader
import os
import json
from datetime import datetime
from pathlib import Path
import time
import logging

class InstagramAutoReposter:
    def __init__(self, config_file="instagram_config.json"):
        """Initialize with config file"""
        self.config_file = Path(config_file)
        self.load_config()
        
        self.loader = instaloader.Instaloader(
            download_videos=True,
            download_video_thumbnails=True,
            download_geotags=False,
            download_comments=False,
            save_metadata=False,
            compress_json=False,
            post_metadata_txt_pattern="",
            filename_pattern="{shortcode}"
        )
        
        self.download_dir = Path("instagram_downloads")
        self.download_dir.mkdir(exist_ok=True)
        self.posted_log = Path("posted_videos.json")
        
        # Setup logging
        self.setup_logging()
        
    def setup_logging(self):
        """Setup logging to file and console"""
        log_file = Path("instagram_reposter.log")
        
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s - %(levelname)s - %(message)s',
            handlers=[
                logging.FileHandler(log_file, encoding='utf-8'),
                logging.StreamHandler()
            ]
        )
        self.logger = logging.getLogger(__name__)
    
    def load_config(self):
        """Load configuration from JSON file"""
        if not self.config_file.exists():
            raise FileNotFoundError(f"Config file not found: {self.config_file}")
        
        with open(self.config_file, 'r') as f:
            config = json.load(f)
        
        self.source_username = config['source_username']
        self.target_username = config['target_username']
        self.target_password = config['target_password']
        self.add_attribution = config.get('add_attribution', False)
        self.attribution_text = config.get('attribution_text', '')
        self.max_videos = config.get('max_videos_per_run', 1)
        self.auto_upload = config.get('auto_upload', True)
        self.shuffle_videos = config.get('shuffle_videos', False)
        
    def load_posted_history(self):
        """Load history of already posted videos"""
        if self.posted_log.exists():
            with open(self.posted_log, 'r') as f:
                return json.load(f)
        return []
    
    def save_posted_history(self, history):
        """Save history of posted videos"""
        with open(self.posted_log, 'w') as f:
            json.dump(history, f, indent=2)
    
    def get_latest_video(self):
        """
        Download the latest video from source account
        
        Returns:
            tuple: (video_path, caption, shortcode) or (None, None, None)
        """
        try:
            self.logger.info(f"Fetching posts from @{self.source_username}...")
            profile = instaloader.Profile.from_username(
                self.loader.context, 
                self.source_username
            )
            
            posted_history = self.load_posted_history()
            
            # Check only recent posts (first 20) to avoid rate limits
            post_count = 0
            max_posts_to_check = 20
            
            for post in profile.get_posts():
                post_count += 1
                
                # Stop after checking first 20 posts
                if post_count > max_posts_to_check:
                    self.logger.info(f"Checked {max_posts_to_check} recent posts, stopping.")
                    break
                
                if post.is_video:
                    # Check if already posted
                    if post.shortcode in posted_history:
                        self.logger.info(f"Video {post.shortcode} already posted, skipping...")
                        continue
                    
                    self.logger.info(f"Found new video: {post.shortcode}")
                    self.logger.info(f"Posted on: {post.date}")
                    
                    # Download the post
                    try:
                        target_dir = self.download_dir / post.shortcode
                        target_dir.mkdir(exist_ok=True)
                        self.logger.info(f"Downloading to: {target_dir}")
                        
                        # Download video directly
                        video_url = post.video_url
                        if video_url:
                            import requests
                            video_path = target_dir / f"{post.shortcode}.mp4"
                            response = requests.get(video_url, stream=True)
                            response.raise_for_status()
                            
                            with open(video_path, 'wb') as f:
                                for chunk in response.iter_content(chunk_size=8192):
                                    f.write(chunk)
                            
                            caption = post.caption if post.caption else ""
                            
                            # Add attribution if configured
                            if self.add_attribution and self.attribution_text:
                                caption = f"{caption}\n\n{self.attribution_text}"
                            
                            self.logger.info(f"Downloaded: {video_path}")
                            return str(video_path), caption, post.shortcode
                        else:
                            self.logger.warning(f"No video URL found for {post.shortcode}")
                    except Exception as e:
                        self.logger.error(f"Failed to download {post.shortcode}: {e}")
                        # Continue to next video on error
                        continue
                    
            self.logger.info("No new videos found in recent posts.")
            return None, None, None
            
        except Exception as e:
            self.logger.error(f"Error downloading video: {e}")
            return None, None, None
    
    def upload_video(self, video_path, caption):
        """
        Upload video to target account using instagrapi
        
        Args:
            video_path: Path to video file
            caption: Caption for the post
        
        Returns:
            bool: Success status
        """
        try:
            from instagrapi import Client
            from instagrapi.exceptions import LoginRequired, ChallengeRequired
            
            client = Client()
            
            # Try to load session
            session_file = Path("instagram_session.json")
            if session_file.exists():
                try:
                    client.load_settings(session_file)
                    client.login(self.target_username, self.target_password)
                    self.logger.info("Logged in using saved session")
                except:
                    self.logger.info("Session expired, logging in fresh...")
                    client.login(self.target_username, self.target_password)
                    client.dump_settings(session_file)
            else:
                self.logger.info(f"Logging in to @{self.target_username}...")
                client.login(self.target_username, self.target_password)
                client.dump_settings(session_file)
            
            self.logger.info(f"Uploading video to @{self.target_username}...")
            
            # Upload video
            media = client.video_upload(
                video_path,
                caption=caption
            )
            
            self.logger.info(f"Video uploaded successfully!")
            self.logger.info(f"Post URL: https://www.instagram.com/p/{media.code}/")
            
            return True
            
        except ImportError:
            self.logger.error("instagrapi library not installed.")
            self.logger.error("Install with: pip install instagrapi")
            return False
        except ChallengeRequired as e:
            self.logger.error(f"Challenge required: {e}")
            self.logger.error("Instagram requires verification. Please login manually on this device first.")
            return False
        except LoginRequired as e:
            self.logger.error(f"Login failed: {e}")
            return False
        except Exception as e:
            self.logger.error(f"Upload failed: {e}")
            return False
    
    def collect_new_videos(self):
        """Collect metadata for new videos without downloading"""
        try:
            self.logger.info(f"Collecting videos from @{self.source_username}...")
            
            # Use instagrapi to get videos (more reliable)
            from instagrapi import Client
            
            client = Client()
            session_file = Path("instagram_session.json")
            
            if session_file.exists():
                try:
                    client.load_settings(session_file)
                    client.login(self.target_username, self.target_password)
                except:
                    client.login(self.target_username, self.target_password)
                    client.dump_settings(session_file)
            else:
                client.login(self.target_username, self.target_password)
                client.dump_settings(session_file)
            
            # Get user ID
            user_id = client.user_id_from_username(self.source_username)
            
            # Get recent media
            medias = client.user_medias(user_id, amount=100)
            
            posted_history = self.load_posted_history()
            new_videos = []
            
            for media in medias:
                if media.media_type == 2:  # Video type
                    if media.code not in posted_history:
                        new_videos.append({
                            'shortcode': media.code,
                            'url': media.video_url,
                            'caption': media.caption_text if media.caption_text else "",
                            'date': media.taken_at
                        })
                        
                        if len(new_videos) >= self.max_videos:
                            break
            
            return new_videos
        except Exception as e:
            self.logger.error(f"Error collecting videos: {e}")
            return []
    
    def run(self):
        """Main execution flow - fully automated"""
        self.logger.info("=" * 60)
        self.logger.info("Instagram Video Auto Cross-Poster - STARTING")
        self.logger.info("=" * 60)
        self.logger.info(f"Source: @{self.source_username}")
        self.logger.info(f"Target: @{self.target_username}")
        self.logger.info(f"Auto-upload: {self.auto_upload}")
        self.logger.info(f"Max videos per run: {self.max_videos}")
        self.logger.info(f"Shuffle mode: {self.shuffle_videos}")
        
        posted_count = 0
        
        # If shuffle mode, collect all videos first then shuffle
        if self.shuffle_videos:
            self.logger.info("Collecting videos to shuffle...")
            videos_to_process = self.collect_new_videos()
            
            if not videos_to_process:
                self.logger.info("No new videos found.")
                self.logger.info("=" * 60)
                return False
            
            # Shuffle the videos
            import random
            random.shuffle(videos_to_process)
            self.logger.info(f"Found {len(videos_to_process)} videos, shuffled order.")
            
            # Process each video
            for i, video_info in enumerate(videos_to_process):
                self.logger.info(f"\n--- Processing video {i+1}/{len(videos_to_process)} ---")
                self.logger.info(f"Shortcode: {video_info['shortcode']}")
                
                # Download video
                try:
                    import requests
                    target_dir = self.download_dir / video_info['shortcode']
                    target_dir.mkdir(exist_ok=True)
                    
                    video_path = target_dir / f"{video_info['shortcode']}.mp4"
                    response = requests.get(video_info['url'], stream=True)
                    response.raise_for_status()
                    
                    with open(video_path, 'wb') as f:
                        for chunk in response.iter_content(chunk_size=8192):
                            f.write(chunk)
                    
                    caption = video_info['caption']
                    if self.add_attribution and self.attribution_text:
                        caption = f"{caption}\n\n{self.attribution_text}"
                    
                    self.logger.info(f"Downloaded: {video_path}")
                    self.logger.info(f"Caption: {caption[:100]}..." if len(caption) > 100 else f"Caption: {caption}")
                    
                    # Upload if configured
                    if self.auto_upload:
                        success = self.upload_video(str(video_path), caption)
                        
                        if success:
                            history = self.load_posted_history()
                            history.append(video_info['shortcode'])
                            self.save_posted_history(history)
                            self.logger.info(f"Marked {video_info['shortcode']} as posted.")
                            posted_count += 1
                            
                            # Delete local files
                            try:
                                import shutil
                                shutil.rmtree(target_dir)
                                self.logger.info(f"Deleted local files: {target_dir}")
                            except Exception as e:
                                self.logger.warning(f"Could not delete local files: {e}")
                            
                            # Wait between uploads
                            if i < len(videos_to_process) - 1:
                                import time
                                self.logger.info("Waiting 30 seconds before next upload...")
                                time.sleep(30)
                        else:
                            self.logger.error("Upload failed.")
                    
                except Exception as e:
                    self.logger.error(f"Error processing {video_info['shortcode']}: {e}")
                    continue
        
        else:
            # Original sequential processing
            for i in range(self.max_videos):
                self.logger.info(f"\n--- Processing video {i+1}/{self.max_videos} ---")
                
                # Download latest video from source
                video_path, caption, shortcode = self.get_latest_video()
                
                if not video_path:
                    self.logger.info("No more new videos to post.")
                    break
                
                self.logger.info(f"Caption: {caption[:100]}..." if len(caption) > 100 else f"Caption: {caption}")
                
                # Auto-upload if configured
                if self.auto_upload:
                    success = self.upload_video(video_path, caption)
                    
                    if success:
                        # Mark as posted
                        history = self.load_posted_history()
                        history.append(shortcode)
                        self.save_posted_history(history)
                        self.logger.info(f"Marked {shortcode} as posted.")
                        posted_count += 1
                        
                        # Delete the video folder after successful upload
                        try:
                            import shutil
                            video_folder = Path(video_path).parent
                            shutil.rmtree(video_folder)
                            self.logger.info(f"Deleted local files: {video_folder}")
                        except Exception as e:
                            self.logger.warning(f"Could not delete local files: {e}")
                        
                        # Wait between uploads to avoid rate limits
                        if i < self.max_videos - 1:
                            import time
                            self.logger.info("Waiting 30 seconds before next upload...")
                            time.sleep(30)
                    else:
                        self.logger.error("Upload failed. Video downloaded but not posted.")
                else:
                    self.logger.info(f"Video downloaded to: {video_path}")
                    self.logger.info("Auto-upload disabled. Please upload manually.")
        
        self.logger.info("=" * 60)
        if posted_count > 0:
            self.logger.info(f"SUCCESS: {posted_count} video(s) posted successfully!")
            self.logger.info("=" * 60)
            return True
        else:
            self.logger.info("No videos were posted.")
            self.logger.info("=" * 60)
            return False


def main():
    """Main entry point"""
    try:
        reposter = InstagramAutoReposter("instagram_config.json")
        success = reposter.run()
        
        if success:
            exit(0)  # Success
        else:
            exit(1)  # No new content or failed
            
    except Exception as e:
        logging.error(f"Fatal error: {e}")
        exit(2)  # Error


if __name__ == "__main__":
    main()
